package dev.zedo.visualvm.languages;

import java.awt.event.ActionEvent;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ResourceBundle;
import javax.swing.AbstractAction;
import javax.swing.JFileChooser;
import javax.swing.JOptionPane;
import javax.swing.SwingWorker;
import javax.swing.filechooser.FileNameExtensionFilter;
import org.netbeans.api.autoupdate.InstallSupport;
import org.netbeans.api.autoupdate.OperationContainer;
import org.netbeans.api.autoupdate.UpdateManager;
import org.netbeans.api.autoupdate.UpdateUnit;
import org.netbeans.api.autoupdate.UpdateUnitProvider;
import org.netbeans.api.autoupdate.UpdateUnitProviderFactory;
import org.netbeans.modules.autoupdate.ui.api.PluginManager;
import org.openide.modules.Places;
import org.openide.windows.WindowManager;

public final class ImportAction extends AbstractAction {
    private static final ResourceBundle LABELS = ResourceBundle.getBundle("dev.zedo.visualvm.languages.Bundle");
    private static boolean restartPending;
    private static boolean busy;

    public ImportAction() {
        super(LABELS.getString("action"));
    }

    @Override public void actionPerformed(ActionEvent event) {
        if (restartPending) {
            message("pending", JOptionPane.INFORMATION_MESSAGE);
            return;
        }
        JFileChooser chooser = new JFileChooser();
        chooser.setDialogTitle(LABELS.getString("action"));
        chooser.setAcceptAllFileFilterUsed(false);
        chooser.setFileFilter(new FileNameExtensionFilter(LABELS.getString("filter"), "vvm-lang", "zip"));
        if (chooser.showOpenDialog(WindowManager.getDefault().getMainWindow()) != JFileChooser.APPROVE_OPTION) return;
        importPack(chooser.getSelectedFile().toPath(), null);
    }

    static void importPack(Path input, Repository.Release release) {
        if (restartPending || busy) {
            message(restartPending ? "pending" : "busy", JOptionPane.INFORMATION_MESSAGE);
            return;
        }
        busy = true;
        new SwingWorker<Overlay.Import, Void>() {
            private Path update;

            @Override protected Overlay.Import doInBackground() throws IOException {
                update = Files.createTempFile("visualvm-language-", ".nbm");
                return new Overlay(Places.getUserDirectory().toPath()).prepare(input, update,
                        release != null ? release.checksum : null, release != null ? release.locale : null);
            }

            @Override protected void done() {
                try {
                    Overlay.Import result = get();
                    if (!result.deferred.isEmpty()) {
                        JOptionPane.showMessageDialog(WindowManager.getDefault().getMainWindow(),
                                java.text.MessageFormat.format(LABELS.getString("deferred"), result.deferred.size()),
                                LABELS.getString("action"), JOptionPane.INFORMATION_MESSAGE);
                    }
                    if (result.changes > 0) restartPending = install(update, result.module);
                    else if (result.deferred.isEmpty()) message("unchanged", JOptionPane.INFORMATION_MESSAGE);
                } catch (Exception failure) {
                    Throwable cause = failure.getCause() != null ? failure.getCause() : failure;
                    JOptionPane.showMessageDialog(WindowManager.getDefault().getMainWindow(), cause.getMessage(),
                                                  LABELS.getString("action"), JOptionPane.ERROR_MESSAGE);
                } finally {
                    if (update != null) update.toFile().delete();
                    busy = false;
                }
            }
        }.execute();
    }

    private static boolean install(Path update, String module) throws IOException {
        UpdateUnitProviderFactory factory = UpdateUnitProviderFactory.getDefault();
        UpdateUnitProvider provider = factory.create(update.getFileName().toString(), update.toFile());
        try {
            for (UpdateUnit unit : provider.getUpdateUnits(UpdateManager.TYPE.MODULE)) {
                if (module.equals(unit.getCodeName()) && !unit.getAvailableUpdates().isEmpty()) {
                    OperationContainer<InstallSupport> operation = unit.getInstalled() == null
                            ? OperationContainer.createForInstall() : OperationContainer.createForUpdate();
                    operation.add(unit, unit.getAvailableUpdates().get(0));
                    return PluginManager.openInstallWizard(operation);
                }
            }
            throw new IOException("No update was found for the installed language pack.");
        } finally {
            factory.remove(provider);
        }
    }

    private static void message(String key, int type) {
        JOptionPane.showMessageDialog(WindowManager.getDefault().getMainWindow(), LABELS.getString(key),
                                      LABELS.getString("action"), type);
    }
}
