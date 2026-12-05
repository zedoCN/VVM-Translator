package dev.zedo.visualvm.languages;

import java.awt.BorderLayout;
import java.awt.FlowLayout;
import java.awt.event.ActionEvent;
import java.beans.PropertyChangeListener;
import java.beans.PropertyChangeSupport;
import java.io.IOException;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.ResourceBundle;
import java.util.Set;
import java.util.prefs.BackingStoreException;
import java.util.prefs.Preferences;
import javax.swing.AbstractAction;
import javax.swing.BorderFactory;
import javax.swing.Box;
import javax.swing.BoxLayout;
import javax.swing.Icon;
import javax.swing.JButton;
import javax.swing.JCheckBox;
import javax.swing.JComboBox;
import javax.swing.JComponent;
import javax.swing.JFileChooser;
import javax.swing.JLabel;
import javax.swing.JOptionPane;
import javax.swing.JPanel;
import javax.swing.JTextField;
import javax.swing.SwingWorker;
import javax.swing.event.DocumentEvent;
import javax.swing.event.DocumentListener;
import org.netbeans.api.options.OptionsDisplayer;
import org.netbeans.spi.options.OptionsCategory;
import org.netbeans.spi.options.OptionsPanelController;
import org.openide.modules.Places;
import org.openide.util.HelpCtx;
import org.openide.util.ImageUtilities;
import org.openide.util.Lookup;
import org.openide.util.NbPreferences;

public final class LanguageOptions extends OptionsCategory {
    private static final ResourceBundle TEXT = ResourceBundle.getBundle("dev.zedo.visualvm.languages.Bundle");
    private static final String ID = "dev-zedo-visualvm-languages-LanguageOptions";
    private static final String ICONS = "dev/zedo/visualvm/languages/";

    @Override public Icon getIcon() {
        return ImageUtilities.loadImageIcon(ICONS + "languages32.png", true);
    }
    @Override public String getCategoryName() { return text("settings"); }
    @Override public String getTitle() { return text("settings"); }
    @Override public OptionsPanelController create() { return new Controller(); }

    public static final class OpenAction extends AbstractAction {
        public OpenAction() {
            super(text("settings.action"), ImageUtilities.loadImageIcon(ICONS + "languages16.png", false));
        }
        @Override public void actionPerformed(ActionEvent event) { OptionsDisplayer.getDefault().open(ID); }
    }

    private static String text(String key) { return TEXT.getString(key); }

    private static final class Controller extends OptionsPanelController {
        private final PropertyChangeSupport events = new PropertyChangeSupport(this);
        private Panel panel;

        @Override public void update() { panel().load(); }
        @Override public void cancel() { panel().load(); }
        @Override public void applyChanges() {
            try { panel().save(); } catch (Exception error) { panel().error(error); }
        }
        @Override public boolean isValid() { return panel().valid(); }
        @Override public boolean isChanged() { return panel().changed(); }
        @Override public HelpCtx getHelpCtx() { return HelpCtx.DEFAULT_HELP; }
        @Override public JComponent getComponent(Lookup lookup) { return panel(); }
        @Override public void addPropertyChangeListener(PropertyChangeListener listener) { events.addPropertyChangeListener(listener); }
        @Override public void removePropertyChangeListener(PropertyChangeListener listener) { events.removePropertyChangeListener(listener); }

        private Panel panel() {
            if (panel == null) panel = new Panel(() -> {
                events.firePropertyChange(PROP_CHANGED, null, null);
                events.firePropertyChange(PROP_VALID, null, null);
            });
            return panel;
        }
    }

    private static final class Language {
        final String code;
        Language(String code) { this.code = code; }
        @Override public String toString() {
            if (code.isEmpty()) return text("system.language");
            Locale locale = Locale.forLanguageTag(code.replace('_', '-'));
            return locale.getDisplayName(locale) + " (" + code + ")";
        }
    }

    private static final class Panel extends JPanel {
        private final Preferences preferences = NbPreferences.forModule(LanguageOptions.class);
        private final JComboBox<Language> languages = new JComboBox<>();
        private final JCheckBox online = new JCheckBox(text("online"));
        private final JTextField address = new JTextField(38);
        private final JTextField storage = new JTextField(38);
        private final JButton check = new JButton(text("check"));
        private final JButton download = new JButton(text("download"));
        private final JComboBox<Repository.Release> releases = new JComboBox<>();
        private final JLabel status = new JLabel(" ");
        private final Set<String> upToDate = new HashSet<>();
        private final Runnable changed;
        private Overlay installed;
        private String savedLocale = "";
        private boolean working;
        private boolean loading;

        Panel(Runnable changed) {
            this.changed = changed;
            setLayout(new BoxLayout(this, BoxLayout.Y_AXIS));
            setBorder(BorderFactory.createEmptyBorder(10, 10, 10, 10));
            JButton local = new JButton(text("action"));
            local.addActionListener(new ImportAction());
            JButton browse = new JButton(text("browse"));
            browse.addActionListener(event -> chooseStorage());
            releases.setRenderer(new javax.swing.DefaultListCellRenderer() {
                @Override public java.awt.Component getListCellRendererComponent(javax.swing.JList<?> list, Object item,
                        int index, boolean selected, boolean focused) {
                    super.getListCellRendererComponent(list, item, index, selected, focused);
                    if (item instanceof Repository.Release) {
                        Repository.Release r = (Repository.Release) item;
                        setText(r.name + " (" + r.locale + ") · " + r.version
                                + (hasDownload(r) ? " · " + text("up.to.date") : ""));
                    }
                    return this;
                }
            });
            add(row(new JLabel(text("language")), languages));
            add(row(new JLabel(text("current.language") + " " + Locale.getDefault().toLanguageTag()), local));
            add(row(new JLabel(text("saved.restart"))));
            add(Box.createVerticalStrut(12));
            add(row(online));
            add(row(new JLabel(text("index")), address));
            add(row(new JLabel(text("storage")), storage, browse));
            add(row(check, releases, download));
            add(row(status));
            add(Box.createVerticalGlue());
            check.addActionListener(event -> checkRepository());
            download.addActionListener(event -> downloadSelected());
            languages.addActionListener(event -> notifyChanged(false));
            online.addActionListener(event -> notifyChanged(true));
            releases.addActionListener(event -> controls());
            edits(address, true);
            edits(storage, false);
        }

        private static JPanel row(JComponent... fields) {
            JPanel row = new JPanel(new FlowLayout(FlowLayout.LEADING));
            for (JComponent field : fields) row.add(field);
            row.setAlignmentX(LEFT_ALIGNMENT);
            return row;
        }

        private String storageDefault() {
            return Places.getUserDirectory().toPath().resolve("vvm-translator/packs").toString();
        }

        void load() {
            loading = true;
            try {
                installed = new Overlay(Places.getUserDirectory().toPath());
                savedLocale = StartupLocale.read();
                languages.removeAllItems();
                languages.addItem(new Language(""));
                languages.addItem(new Language("en"));
                for (String code : installed.languages()) if (!"en".equals(code)) languages.addItem(new Language(code));
                for (int i = 0; i < languages.getItemCount(); i++) {
                    if (languages.getItemAt(i).code.equals(savedLocale)) languages.setSelectedIndex(i);
                }
                online.setSelected(preferences.getBoolean("online", false));
                address.setText(preferences.get("index", Repository.DEFAULT_INDEX));
                storage.setText(preferences.get("storage", storageDefault()));
            } catch (IOException error) {
                error(error);
            } finally {
                loading = false;
            }
            releases.removeAllItems();
            controls();
        }

        private String locale() {
            Language selected = (Language) languages.getSelectedItem();
            return selected == null ? "" : selected.code;
        }

        boolean valid() {
            try {
                if (!online.isSelected()) return true;
                Repository.address(address.getText().trim());
                return Paths.get(storage.getText().trim()).isAbsolute();
            } catch (IOException | RuntimeException error) {
                return false;
            }
        }

        boolean changed() {
            return !locale().equals(savedLocale) || online.isSelected() != preferences.getBoolean("online", false)
                    || !address.getText().trim().equals(preferences.get("index", Repository.DEFAULT_INDEX))
                    || !storage.getText().trim().equals(preferences.get("storage", storageDefault()));
        }

        void save() throws IOException {
            if (!valid()) throw new IOException(text("invalid.settings"));
            if (!locale().equals(savedLocale)) {
                StartupLocale.save(locale());
                savedLocale = locale();
            }
            preferences.putBoolean("online", online.isSelected());
            preferences.put("index", address.getText().trim());
            preferences.put("storage", storage.getText().trim());
            try { preferences.flush(); }
            catch (BackingStoreException error) { throw new IOException("Could not save language preferences.", error); }
        }

        private void edits(JTextField field, boolean clearReleases) {
            field.getDocument().addDocumentListener(new DocumentListener() {
                @Override public void insertUpdate(DocumentEvent event) { notifyChanged(clearReleases); }
                @Override public void removeUpdate(DocumentEvent event) { notifyChanged(clearReleases); }
                @Override public void changedUpdate(DocumentEvent event) { notifyChanged(clearReleases); }
            });
        }

        private void notifyChanged(boolean clearReleases) {
            if (loading) return;
            if (clearReleases) releases.removeAllItems();
            controls();
            changed.run();
        }

        private boolean hasDownload(Repository.Release release) {
            return upToDate.contains(release.locale);
        }

        private void controls() {
            boolean enabled = online.isSelected() && !working;
            online.setEnabled(!working);
            address.setEnabled(enabled);
            check.setEnabled(enabled && installed != null && valid());
            releases.setEnabled(enabled && releases.getItemCount() != 0);
            Repository.Release release = (Repository.Release) releases.getSelectedItem();
            download.setEnabled(enabled && release != null && !hasDownload(release) && valid());
        }

        private void checkRepository() {
            if (!online.isSelected() || !valid() || installed == null) return;
            String url = address.getText().trim();
            working = true;
            controls();
            status.setText(text("checking"));
            new SwingWorker<List<Repository.Release>, Void>() {
                private final Set<String> verified = new HashSet<>();
                @Override protected List<Repository.Release> doInBackground() throws IOException {
                    List<Repository.Release> found = Repository.check(url, installed.visualvmVersion());
                    for (Repository.Release release : found) {
                        if (installed.hasDownload(release.locale, release.checksum)) verified.add(release.locale);
                    }
                    return found;
                }
                @Override protected void done() {
                    try {
                        List<Repository.Release> found = get();
                        releases.removeAllItems();
                        upToDate.clear();
                        upToDate.addAll(verified);
                        for (Repository.Release release : found) releases.addItem(release);
                        status.setText(found.isEmpty() ? text("none.available") : " ");
                    } catch (Exception error) { error(error); }
                    finally { working = false; controls(); }
                }
            }.execute();
        }

        private void downloadSelected() {
            Repository.Release release = (Repository.Release) releases.getSelectedItem();
            if (release == null || !online.isSelected() || !valid()) return;
            Path folder = Paths.get(storage.getText().trim());
            working = true;
            controls();
            status.setText(text("downloading"));
            new SwingWorker<Path, Void>() {
                @Override protected Path doInBackground() throws IOException { return Repository.download(release, folder); }
                @Override protected void done() {
                    try {
                        Path file = get();
                        status.setText(text("downloaded"));
                        ImportAction.importPack(file, release);
                    } catch (Exception error) { error(error); }
                    finally { working = false; controls(); }
                }
            }.execute();
        }

        private void chooseStorage() {
            JFileChooser chooser = new JFileChooser();
            chooser.setFileSelectionMode(JFileChooser.DIRECTORIES_ONLY);
            if (chooser.showOpenDialog(this) == JFileChooser.APPROVE_OPTION) {
                storage.setText(chooser.getSelectedFile().getAbsolutePath());
            }
        }

        void error(Exception error) {
            Throwable cause = error.getCause() != null ? error.getCause() : error;
            status.setText(cause.getMessage());
            JOptionPane.showMessageDialog(this, cause.getMessage(), text("settings"), JOptionPane.ERROR_MESSAGE);
        }
    }
}
