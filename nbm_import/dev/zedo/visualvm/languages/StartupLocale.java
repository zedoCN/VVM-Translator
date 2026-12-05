package dev.zedo.visualvm.languages;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.AtomicMoveNotSupportedException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.nio.file.StandardCopyOption;
import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import org.openide.LifecycleManager;
import org.openide.modules.Places;

final class StartupLocale {
    private static final String BEGIN = "# BEGIN VVM-Translator locale";
    private static final String END = "# END VVM-Translator locale";
    private static final String OPTIONS = "visualvm_default_options=";
    private static final Pattern BLOCK = Pattern.compile("(?m)^" + BEGIN + "\\r?\\n[^\\r\\n]*\\r?\\n" + END + "(?:\\r?\\n|$)");
    private static final Pattern OPTION_LINE = Pattern.compile("(?m)^\\s*" + OPTIONS + "\"([^\\r\\n]*)\"[\\t ]*$");

    private StartupLocale() {}

    static String read() throws IOException {
        try {
            Matcher block = BLOCK.matcher(contents(config(Places.getUserDirectory().toPath())));
            if (!block.find()) return "";
            Matcher locale = Pattern.compile(" --locale ([a-z]{2,3}(?::(?:[A-Z]{2}|[0-9]{3}))?)\"").matcher(block.group());
            if (!locale.find()) throw new IOException("Invalid managed startup language.");
            return locale.group(1).replace(':', '_');
        } catch (java.nio.file.NoSuchFileException ignored) {
            return "";
        }
    }

    static void save(String locale) throws IOException {
        Path profile = Places.getUserDirectory().toPath().toRealPath();
        Path file = config(profile);
        String previous = Files.exists(file) ? contents(file) : "";
        boolean windows = windows();
        String defaults = windows ? contents(root().resolve("etc/visualvm.conf")) : "";
        String next = rewrite(previous, defaults, locale, windows);
        if (previous.equals(next)) return;
        Files.createDirectories(file.getParent());
        if (!file.getParent().toRealPath().startsWith(profile) || Files.isSymbolicLink(file)) {
            throw new IOException("The startup configuration is outside the VisualVM profile.");
        }
        Path stage = Files.createTempFile(file.getParent(), ".vvm-locale-", ".conf");
        try {
            Files.write(stage, next.getBytes(StandardCharsets.ISO_8859_1));
            try {
                Files.move(stage, file, StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
            } catch (AtomicMoveNotSupportedException ignored) {
                Files.move(stage, file, StandardCopyOption.REPLACE_EXISTING);
            }
        } finally {
            Files.deleteIfExists(stage);
        }
    }

    static String rewrite(String previous, String defaults, String locale, boolean windows) throws IOException {
        if (!locale.isEmpty() && !Overlay.validLocale(locale)) throw new IOException("Invalid startup language.");
        String next = BLOCK.matcher(previous).replaceAll("");
        if (locale.isEmpty()) return next;
        String ending = previous.contains("\r\n") ? "\r\n" : "\n";
        String prefix = "${visualvm_default_options}";
        if (windows) {
            prefix = null;
            Matcher options = OPTION_LINE.matcher(defaults + "\n" + next);
            while (options.find()) prefix = options.group(1);
            if (prefix == null) throw new IOException("Cannot read VisualVM's Windows startup options.");
        }
        if (!next.isEmpty() && !next.endsWith("\n")) next += ending;
        return next + BEGIN + ending + OPTIONS + '"' + prefix + " --locale " + locale.replace('_', ':') + '"'
               + ending + END + ending;
    }

    static void restart() throws IOException {
        Path profile = Places.getUserDirectory().toPath().toRealPath();
        Path launcher = root().resolve(windows() ? "bin/visualvm.exe" : "bin/visualvm");
        if (!Files.isRegularFile(launcher)) throw new IOException("Cannot locate the VisualVM launcher.");
        Path marker = profile.resolve("modules/" + Overlay.STEM + ".jar");
        Path java = Paths.get(System.getProperty("java.home"), windows() ? "bin/java.exe" : "bin/java");
        Path log = Places.getCacheSubfile("vvm-language-restart.log").toPath();
        Path jdk = Paths.get(System.getProperty("jdk.home", System.getProperty("java.home")));
        new ProcessBuilder(java.toString(), "-classpath", marker.toString(), Relaunch.class.getName(),
                           profile.toString(), launcher.toString(), Places.getCacheDirectory().getAbsolutePath(), jdk.toString())
                .redirectErrorStream(true).redirectOutput(log.toFile()).start();
        LifecycleManager.getDefault().exit();
    }

    private static Path root() {
        return Paths.get(System.getProperty("netbeans.home")).getParent();
    }

    private static Path config(Path profile) {
        return profile.resolve("etc/visualvm.conf");
    }

    private static String contents(Path path) throws IOException {
        return new String(Files.readAllBytes(path), StandardCharsets.ISO_8859_1);
    }

    private static boolean windows() {
        return System.getProperty("os.name").toLowerCase(Locale.ROOT).startsWith("windows");
    }
}
