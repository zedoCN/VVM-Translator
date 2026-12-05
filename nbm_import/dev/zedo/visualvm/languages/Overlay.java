package dev.zedo.visualvm.languages;

import com.formdev.flatlaf.json.Json;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Properties;
import java.util.Set;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;
import java.util.zip.ZipOutputStream;

final class Overlay {
    static final int MAX_ARCHIVE = 32 * 1024 * 1024;
    private final Path userdir;
    private final LocaleModules installed;
    private final SourceBundles sources;
    private final Properties manager;

    static final class Import {
        final String module;
        final int changes;
        final Set<String> deferred;

        Import(String module, int changes, Set<String> deferred) {
            this.module = module;
            this.changes = changes;
            this.deferred = deferred;
        }
    }

    Overlay(Path userdir) throws IOException {
        this(userdir, SourceBundles.applicationClusters());
    }

    Overlay(Path userdir, List<Path> applicationClusters) throws IOException {
        this.userdir = userdir.toRealPath();
        installed = new LocaleModules(this.userdir);
        sources = new SourceBundles(this.userdir, applicationClusters);
        try (InputStream metadata = Overlay.class.getResourceAsStream("manager.properties")) {
            check(metadata != null, "Missing language manager metadata.");
            manager = properties(read(metadata, 8192));
        }
    }

    static boolean validLocale(String locale) {
        return locale.matches("[a-z]{2,3}(?:_(?:[A-Z]{2}|[0-9]{3}))?");
    }

    Set<String> languages() throws IOException { return installed.languages(); }

    String visualvmVersion() { return manager.getProperty("visualvm"); }

    boolean hasDownload(String locale, String checksum) throws IOException {
        Properties state = installed.state(locale);
        if (!checksum.equals(state.getProperty("checksum"))) return false;
        for (String module : state.getProperty("deferred", "").split(",")) {
            if (!module.isEmpty() && sources.module(module) != null) return false;
        }
        return true;
    }

    Import prepare(Path input, Path output, String checksum, String expectedLocale) throws IOException {
        check(input.getFileName().toString().toLowerCase(Locale.ROOT).endsWith(".vvm-lang"),
              "Use a .vvm-lang language file.");
        byte[] data = readFile(input);
        check(checksum == null || checksum.equals(sha256(data)), "The language download checksum does not match.");
        Map<String, byte[]> entries = unzip(data);
        Map<?, ?> pack = json(entries.remove("manifest.json"));
        String locale = string(pack.get("locale"));
        check("1".equals(String.valueOf(pack.get("schema"))), "Unsupported language file format.");
        check(visualvmVersion().equals(pack.get("visualvm_version")), "The language file targets a different VisualVM version.");
        check(validLocale(locale), "Invalid Java locale: " + locale);
        check(expectedLocale == null || expectedLocale.equals(locale), "The downloaded pack has an unexpected locale.");
        Map<?, ?> files = object(pack.get("files"));
        check(!files.isEmpty() && files.keySet().equals(entries.keySet()), "Unexpected entries in the language file.");

        Map<String, byte[]> owned = installed.ownedJars(locale);
        Set<String> deferred = new LinkedHashSet<>();
        int changes = 0;
        int available = 0;
        int expanded = MAX_ARCHIVE;
        for (Map.Entry<String, byte[]> entry : entries.entrySet()) {
            String name = entry.getKey();
            Map<?, ?> declared = object(files.get(name));
            String owner = string(declared.get("module"));
            Path sourceArchive = sources.module(owner);
            String stem = owner.substring(0, owner.indexOf('/') + 1) + "locale/"
                    + owner.substring(owner.indexOf('/') + 1, owner.length() - 4);
            boolean branded = name.equals(stem + "_visualvm_" + locale + ".jar");
            check(branded || name.equals(stem + "_" + locale + ".jar"), "Unexpected locale JAR: " + name);
            check(sha256(entry.getValue()).equals(declared.get("sha256")), "Incorrect checksum: " + name);
            if (sourceArchive == null && "true".equals(declared.get("optional"))) {
                deferred.add(owner);
                continue;
            }
            check(sourceArchive != null, "Missing required source module: " + owner);
            if (!owned.containsKey(name)) {
                check(Files.notExists(userdir.resolve(name), java.nio.file.LinkOption.NOFOLLOW_LINKS),
                      "This locale JAR is already owned by another installation: " + name);
            }
            available++;
            Map<String, byte[]> patch = unzip(entry.getValue(), expanded);
            for (byte[] contents : patch.values()) expanded -= contents.length;
            Map<?, ?> digests = object(declared.get("source_digests"));
            check(!patch.isEmpty() && patch.keySet().equals(digests.keySet()), "Unexpected resources: " + name);
            Map<String, byte[]> current = owned.containsKey(name) ? unzip(owned.get(name)) : new LinkedHashMap<>();
            for (Map.Entry<String, byte[]> resource : patch.entrySet()) {
                String path = resource.getKey();
                String suffix = "_" + locale + ".properties";
                check(path.endsWith(suffix), "Unexpected translated resource: " + path);
                String source = path.substring(0, path.length() - suffix.length()) + ".properties";
                boolean brandedResource = source.equals(SourceBundles.BRANDING)
                        || source.endsWith("/" + SourceBundles.BRANDING);
                check(brandedResource == branded, "Unexpected branding: " + path);
                Properties replacements = properties(resource.getValue());
                check(!replacements.isEmpty(), "No translated entries: " + path);
                Properties original = sources.load(sourceArchive, source);
                check(SourceBundles.digest(original, replacements.stringPropertyNames()).equals(digests.get(path)),
                      "Source text changed in " + owner + ": " + source);
                Properties currentProps = current.containsKey(path) ? properties(current.get(path)) : new Properties();
                for (String key : replacements.stringPropertyNames()) {
                    String value = replacements.getProperty(key);
                    check(!value.trim().isEmpty(), "Empty translation: " + key);
                    if (!value.equals(currentProps.getProperty(key))) {
                        currentProps.setProperty(key, value);
                        changes++;
                    }
                }
                current.put(path, store(currentProps));
            }
            owned.put(name, zip(current));
        }
        String codeName = LocaleModules.codeName(locale);
        if (available == 0) return new Import(codeName, 0, deferred);
        Properties previous = installed.state(locale);
        Properties state = new Properties();
        if (checksum != null) state.setProperty("checksum", checksum);
        else if (changes == 0 && previous.getProperty("checksum") != null) {
            state.setProperty("checksum", previous.getProperty("checksum"));
        }
        state.setProperty("deferred", String.join(",", deferred));
        if (changes > 0 || !state.equals(previous) || Files.notExists(installed.marker(locale))) {
            installed.writeNbm(output, locale, visualvmVersion(), manager.getProperty("core"), owned, state);
            return new Import(codeName, Math.max(1, changes), deferred);
        }
        return new Import(codeName, 0, deferred);
    }

    static Map<?, ?> json(byte[] bytes) throws IOException {
        check(bytes != null, "Missing JSON metadata.");
        try (InputStreamReader reader = new InputStreamReader(new ByteArrayInputStream(bytes), StandardCharsets.UTF_8)) {
            return object(Json.parse(reader));
        } catch (RuntimeException error) {
            throw new IOException("Invalid language file metadata.", error);
        }
    }

    static Map<?, ?> object(Object value) throws IOException {
        check(value instanceof Map, "Invalid language file metadata.");
        return (Map<?, ?>) value;
    }

    static String string(Object value) throws IOException {
        check(value instanceof String, "Invalid language file metadata.");
        return (String) value;
    }

    static Properties properties(byte[] bytes) throws IOException {
        Properties props = new Properties();
        props.load(new ByteArrayInputStream(bytes));
        return props;
    }

    static byte[] store(Properties properties) throws IOException {
        ByteArrayOutputStream data = new ByteArrayOutputStream();
        properties.store(data, null);
        return data.toByteArray();
    }

    static byte[] readFile(Path file) throws IOException {
        check(Files.size(file) <= MAX_ARCHIVE, "Language archive is too large.");
        try (InputStream input = Files.newInputStream(file)) {
            return read(input, MAX_ARCHIVE);
        }
    }

    static byte[] read(InputStream input, int remaining) throws IOException {
        ByteArrayOutputStream data = new ByteArrayOutputStream();
        byte[] buffer = new byte[8192];
        for (int n; (n = input.read(buffer)) != -1;) {
            check(n <= remaining, "Language archive is too large.");
            remaining -= n;
            data.write(buffer, 0, n);
        }
        return data.toByteArray();
    }

    static Map<String, byte[]> unzip(byte[] bytes) throws IOException {
        return unzip(bytes, MAX_ARCHIVE);
    }

    private static Map<String, byte[]> unzip(byte[] bytes, int remaining) throws IOException {
        Map<String, byte[]> entries = new LinkedHashMap<>();
        Set<String> names = new HashSet<>();
        try (ZipInputStream zip = new ZipInputStream(new ByteArrayInputStream(bytes))) {
            for (ZipEntry entry; (entry = zip.getNextEntry()) != null;) {
                check(!entry.isDirectory() && names.add(entry.getName()), "Unexpected ZIP entry: " + entry.getName());
                byte[] contents = read(zip, remaining);
                remaining -= contents.length;
                entries.put(entry.getName(), contents);
            }
        }
        return entries;
    }

    static byte[] zip(Map<String, byte[]> files) throws IOException {
        ByteArrayOutputStream data = new ByteArrayOutputStream();
        try (ZipOutputStream zip = new ZipOutputStream(data)) {
            for (Map.Entry<String, byte[]> entry : files.entrySet()) write(zip, entry.getKey(), entry.getValue());
        }
        return data.toByteArray();
    }

    static void write(ZipOutputStream zip, String name, byte[] data) throws IOException {
        zip.putNextEntry(new ZipEntry(name));
        zip.write(data);
        zip.closeEntry();
    }

    static String sha256(byte[] data) throws IOException {
        try {
            byte[] digest = MessageDigest.getInstance("SHA-256").digest(data);
            StringBuilder result = new StringBuilder(64);
            for (byte value : digest) result.append(Character.forDigit((value >> 4) & 15, 16))
                                            .append(Character.forDigit(value & 15, 16));
            return result.toString();
        } catch (NoSuchAlgorithmException error) {
            throw new IOException(error);
        }
    }

    static void check(boolean valid, String message) throws IOException {
        if (!valid) throw new IOException(message);
    }
}
