package dev.zedo.visualvm.languages;

import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Comparator;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Properties;
import java.util.Set;
import java.util.regex.Pattern;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;

final class SourceBundles {
    static final String BRANDING = "Bundle_visualvm.properties";
    private static final String TDA_BUNDLE = "de/grimmfrost/tda/locale.properties";
    private static final Pattern MODULE = Pattern.compile("(?:modules|lib|core)/[A-Za-z0-9][A-Za-z0-9_.-]*\\.jar");
    private static final Comparator<String> CODE_POINTS = (left, right) ->
            compareCodePoints(left, right);
    private final List<Path> clusters;

    SourceBundles(Path profile, List<Path> applicationClusters) {
        clusters = new ArrayList<>();
        clusters.add(profile);
        clusters.addAll(applicationClusters);
    }

    static List<Path> applicationClusters() {
        Set<Path> directories = new LinkedHashSet<>();
        addPaths(directories, System.getProperty("netbeans.home", ""));
        addPaths(directories, System.getProperty("netbeans.dirs", ""));
        return new ArrayList<>(directories);
    }

    private static void addPaths(Set<Path> directories, String paths) {
        for (String path : paths.split(Pattern.quote(File.pathSeparator))) {
            if (!path.isEmpty()) directories.add(Paths.get(path));
        }
    }

    Path module(String name) throws IOException {
        Overlay.check(MODULE.matcher(name).matches(), "Invalid source module: " + name);
        for (Path directory : clusters) {
            Path candidate = directory.resolve(name);
            if (Files.isRegularFile(candidate)) return candidate;
        }
        return null;
    }

    Properties load(Path module, String resource) throws IOException {
        boolean branded = resource.equals(BRANDING) || resource.endsWith("/" + BRANDING);
        boolean base = resource.equals("Bundle.properties") || resource.endsWith("/Bundle.properties");
        Overlay.check(!resource.contains("\\") && !resource.startsWith("/")
                        && !Arrays.asList(resource.split("/")).contains("..")
                        && (base || branded || (TDA_BUNDLE.equals(resource) && module.getFileName().toString().equals("net-java-dev-tda.jar"))),
                      "Unknown source bundle: " + resource);
        Path archive = module;
        if (branded) {
            String filename = module.getFileName().toString();
            String variant = filename.substring(0, filename.length() - 4) + "_visualvm.jar";
            Path sibling = module.resolveSibling("locale/" + variant);
            archive = Files.isRegularFile(sibling) ? sibling : null;
            if (archive == null) {
                for (Path directory : clusters.subList(1, clusters.size())) {
                    Path candidate = directory.resolve(module.getParent().getFileName()).resolve("locale").resolve(variant);
                    if (Files.isRegularFile(candidate)) {
                        archive = candidate;
                        break;
                    }
                }
            }
        } else if (TDA_BUNDLE.equals(resource)) {
            archive = module.resolveSibling("ext/tda.jar");
        }
        Overlay.check(archive != null && Files.isRegularFile(archive), "Missing source archive: " + resource);
        try (ZipFile jar = new ZipFile(archive.toFile())) {
            ZipEntry entry = jar.getEntry(resource);
            Overlay.check(entry != null, "Missing source bundle: " + resource);
            try (InputStream input = jar.getInputStream(entry)) {
                return Overlay.properties(Overlay.read(input, Overlay.MAX_ARCHIVE));
            }
        }
    }

    static String digest(Properties original, Set<String> keys) throws IOException {
        List<String> ordered = new ArrayList<>(keys);
        ordered.sort(CODE_POINTS);
        StringBuilder canonical = new StringBuilder();
        for (String key : ordered) {
            String value = original.getProperty(key);
            Overlay.check(value != null, "Unknown translation key: " + key);
            appendEscaped(canonical, key, true);
            canonical.append('=');
            appendEscaped(canonical, value, false);
            canonical.append('\n');
        }
        return Overlay.sha256(canonical.toString().getBytes(StandardCharsets.US_ASCII));
    }

    private static int compareCodePoints(String left, String right) {
        int a = 0, b = 0;
        while (a < left.length() && b < right.length()) {
            int x = left.codePointAt(a), y = right.codePointAt(b);
            if (x != y) return Integer.compare(x, y);
            a += Character.charCount(x);
            b += Character.charCount(y);
        }
        return Integer.compare(left.length() - a, right.length() - b);
    }

    // Match javaproperties.dumps(..., timestamp=None, sort_keys=True) for existing language files.
    private static void appendEscaped(StringBuilder output, String input, boolean key) {
        for (int i = 0; i < input.length(); i++) {
            char value = input.charAt(i);
            switch (value) {
                case '\n': output.append("\\n"); break;
                case '\r': output.append("\\r"); break;
                case '\t': output.append("\\t"); break;
                case '\f': output.append("\\f"); break;
                default:
                    if (value < ' ' || value >= 127) {
                        output.append("\\u");
                        for (int shift = 12; shift >= 0; shift -= 4) {
                            output.append(Character.forDigit((value >> shift) & 15, 16));
                        }
                    } else {
                        if ("\\#!=:".indexOf(value) >= 0 || (value == ' ' && (key || i == 0))) output.append('\\');
                        output.append(value);
                    }
            }
        }
    }
}
