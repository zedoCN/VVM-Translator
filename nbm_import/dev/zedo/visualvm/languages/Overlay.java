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
import java.util.Arrays;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.Map;
import java.util.Properties;
import java.util.Set;
import java.util.jar.Attributes;
import java.util.jar.Manifest;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;
import java.util.zip.ZipOutputStream;

final class Overlay {
    static final String MODULE = "dev.zedo.visualvm.languages";
    static final String STEM = MODULE.replace('.', '-');
    private static final String PREFIX = "dev/zedo/visualvm/languages/";
    private static final String MODULE_JAR = "modules/" + STEM + ".jar";
    private static final String MODULE_VERSION = "OpenIDE-Module-Specification-Version";
    private static final String MANIFEST = "META-INF/MANIFEST.MF";
    private static final int MAX_ARCHIVE = 32 * 1024 * 1024;

    private final Path userdir;
    private final Map<String, byte[]> module;
    private final Map<?, ?> index;
    private final Properties installed;

    Overlay(Path userdir) throws IOException {
        this.userdir = userdir.toRealPath();
        module = unzip(readFile(ownedFile(MODULE_JAR)));
        index = json(module.get(PREFIX + "index.json"));
        installed = properties(module.get(PREFIX + "installed.properties"));
    }

    int prepare(Path input, Path output) throws IOException {
        return prepare(input, output, null, null);
    }

    static boolean validLocale(String locale) {
        return locale.matches("[a-z]{2,3}(?:_(?:[A-Z]{2}|[0-9]{3}))?");
    }

    Set<String> languages() {
        return values(installed, "locales");
    }

    String visualvmVersion() throws IOException {
        return string(index.get("visualvm"));
    }

    boolean hasDownload(String locale, String checksum) {
        return checksum.equals(installed.getProperty("download." + locale));
    }

    int prepare(Path input, Path output, String checksum, String expectedLocale) throws IOException {
        Map<String, byte[]> entries = unzip(readFile(input));
        Map<?, ?> pack = json(entries.remove("manifest.json"));
        String locale = string(pack.get("locale"));
        Object schema = pack.get("schema");
        check("1".equals(String.valueOf(schema)), "Unsupported language file format.");
        check(index.get("visualvm").equals(pack.get("visualvm_version")), "The language file targets a different VisualVM version.");
        check(validLocale(locale), "Invalid Java locale: " + locale);
        check(expectedLocale == null || expectedLocale.equals(locale), "The downloaded pack has an unexpected locale.");

        Map<?, ?> files = object(pack.get("files"));
        Set<String> owned = values(installed, "files");
        Map<?, ?> sources = object(index.get("sources"));
        check(!files.isEmpty() && files.keySet().equals(entries.keySet()), "Unexpected entries in the language file.");

        Map<String, byte[]> updates = new LinkedHashMap<>();
        int changes = 0;
        int expanded = MAX_ARCHIVE;
        for (Map.Entry<String, byte[]> entry : entries.entrySet()) {
            String name = entry.getKey();
            Map<?, ?> declared = object(files.get(name));
            String owner = string(declared.get("module"));
            check(sources.containsKey(owner), "Unknown source module: " + owner);
            int slash = owner.lastIndexOf('/');
            String stem = owner.substring(0, slash + 1) + "locale/" + owner.substring(slash + 1, owner.length() - 4);
            boolean branded = name.equals(stem + "_visualvm_" + locale + ".jar");
            check(branded || name.equals(stem + "_" + locale + ".jar"), "Unexpected locale JAR: " + name);
            check(sha256(entry.getValue()).equals(declared.get("sha256")), "Incorrect checksum: " + name);
            Map<String, byte[]> patch = unzip(entry.getValue(), expanded);
            for (byte[] contents : patch.values()) expanded -= contents.length;
            Map<?, ?> digests = object(declared.get("source_digests"));
            check(!patch.isEmpty() && patch.keySet().equals(digests.keySet()), "Unexpected resources: " + name);
            if (!owned.contains(name)) {
                check(Files.notExists(userdir.resolve(name), java.nio.file.LinkOption.NOFOLLOW_LINKS),
                      "This locale JAR is already owned by another installation: " + name);
            }
            Map<String, byte[]> current = owned.contains(name)
                    ? unzip(readFile(ownedFile(name))) : new LinkedHashMap<>();
            Map<?, ?> original = object(sources.get(owner));
            for (Map.Entry<String, byte[]> resource : patch.entrySet()) {
                String path = resource.getKey();
                String suffix = "_" + locale + ".properties";
                check(path.endsWith(suffix), "Unexpected translated resource: " + path);
                String source = path.substring(0, path.length() - suffix.length()) + ".properties";
                boolean brandedResource = source.substring(source.lastIndexOf('/') + 1).equals("Bundle_visualvm.properties");
                check(original.containsKey(source) && brandedResource == branded,
                      "Unknown translated resource: " + path);
                Map<?, ?> lines = object(original.get(source));
                Properties replacements = properties(resource.getValue());
                Properties currentProps = current.containsKey(path) ? properties(current.get(path)) : new Properties();
                check(!replacements.isEmpty(), "No translated entries: " + path);
                StringBuilder canonical = new StringBuilder();
                String[] keys = replacements.stringPropertyNames().toArray(new String[0]);
                Arrays.sort(keys, Overlay::compareCodePoints);
                for (String key : keys) {
                    check(lines.containsKey(key), "Unknown translation key: " + key);
                    canonical.append(string(lines.get(key)));
                    check(!replacements.getProperty(key).trim().isEmpty(), "Empty translation: " + key);
                }
                check(sha256(canonical.toString().getBytes(StandardCharsets.US_ASCII)).equals(digests.get(path)),
                      "Source text does not match the installed pack: " + path);
                for (String key : keys) {
                    String value = replacements.getProperty(key);
                    if (!value.equals(currentProps.getProperty(key))) {
                        currentProps.setProperty(key, value);
                        changes++;
                    }
                }
                current.put(path, store(currentProps));
            }
            updates.put(name, zip(current));
        }
        if (changes > 0 || (checksum != null && !hasDownload(locale, checksum))) {
            owned.addAll(updates.keySet());
            Set<String> languages = languages();
            languages.add(locale);
            installed.setProperty("locales", String.join(",", languages));
            installed.setProperty("files", String.join(",", owned));
            if (checksum != null) installed.setProperty("download." + locale, checksum);
            else installed.remove("download." + locale);
            writeUpdate(output, owned, updates);
            return Math.max(1, changes);
        }
        return 0;
    }

    private static Set<String> values(Properties data, String key) {
        Set<String> values = new LinkedHashSet<>(Arrays.asList(data.getProperty(key, "").split(",")));
        values.remove("");
        return values;
    }

    private void writeUpdate(Path output, Set<String> paths, Map<String, byte[]> updates) throws IOException {
        Manifest mf = new Manifest(new ByteArrayInputStream(module.get(MANIFEST)));
        Attributes attributes = mf.getMainAttributes();
        check(MODULE.equals(attributes.getValue("OpenIDE-Module")), "Unexpected language module.");
        String base = string(index.get("version"));
        String installedVersion = attributes.getValue(MODULE_VERSION);
        check(installedVersion.equals(base) || installedVersion.matches(java.util.regex.Pattern.quote(base) + "\\.[0-9]+"),
              "Unexpected installed module version.");
        int revision = installedVersion.equals(base) ? 1
                : Math.addExact(Integer.parseInt(installedVersion.substring(base.length() + 1)), 1);
        String next = base + "." + revision;
        attributes.putValue(MODULE_VERSION, next);
        ByteArrayOutputStream marker = new ByteArrayOutputStream();
        mf.write(marker);
        Map<String, byte[]> files = new LinkedHashMap<>(module);
        files.put(MANIFEST, marker.toByteArray());
        files.put(PREFIX + "installed.properties", store(installed));
        String info = new String(module.get(PREFIX + "info.xml"), StandardCharsets.UTF_8);
        String versionAttribute = MODULE_VERSION + "=\"";
        check(info.contains(versionAttribute + base + "\""), "Missing native update metadata.");
        try (ZipOutputStream nbm = new ZipOutputStream(Files.newOutputStream(output))) {
            write(nbm, "Info/info.xml", info.replace(versionAttribute + base + "\"", versionAttribute + next + "\"")
                   .getBytes(StandardCharsets.UTF_8));
            write(nbm, "netbeans/config/Modules/" + STEM + ".xml", module.get(PREFIX + "config.xml"));
            write(nbm, "netbeans/" + MODULE_JAR, zip(files));
            for (String name : paths) {
                byte[] data = updates.get(name);
                write(nbm, "netbeans/" + name, data != null ? data : readFile(ownedFile(name)));
            }
        }
    }

    private Path ownedFile(String name) throws IOException {
        Path file = userdir.resolve(name).normalize();
        check(file.startsWith(userdir) && file.toRealPath().equals(file), "Unexpected installed file: " + name);
        return file;
    }

    private static int compareCodePoints(String a, String b) {
        int i = 0, j = 0;
        while (i < a.length() && j < b.length()) {
            int left = a.codePointAt(i), right = b.codePointAt(j);
            if (left != right) return Integer.compare(left, right);
            i += Character.charCount(left);
            j += Character.charCount(right);
        }
        return Integer.compare(a.length() - i, b.length() - j);
    }

    static Map<?, ?> json(byte[] bytes) throws IOException {
        check(bytes != null, "Missing JSON metadata.");
        try (InputStreamReader reader = new InputStreamReader(new ByteArrayInputStream(bytes), StandardCharsets.UTF_8)) {
            return object(Json.parse(reader));
        } catch (RuntimeException error) {
            throw new IOException("Invalid language ZIP metadata.", error);
        }
    }

    static Map<?, ?> object(Object value) throws IOException {
        check(value instanceof Map, "Invalid language ZIP metadata.");
        return (Map<?, ?>) value;
    }

    static String string(Object value) throws IOException {
        check(value instanceof String, "Invalid language ZIP metadata.");
        return (String) value;
    }

    private static Properties properties(byte[] bytes) throws IOException {
        Properties props = new Properties();
        props.load(new ByteArrayInputStream(bytes));
        return props;
    }

    private static byte[] store(Properties properties) throws IOException {
        ByteArrayOutputStream data = new ByteArrayOutputStream();
        properties.store(data, null);
        return data.toByteArray();
    }

    private static byte[] readFile(Path file) throws IOException {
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

    private static Map<String, byte[]> unzip(byte[] bytes) throws IOException {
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

    private static byte[] zip(Map<String, byte[]> files) throws IOException {
        ByteArrayOutputStream data = new ByteArrayOutputStream();
        try (ZipOutputStream zip = new ZipOutputStream(data)) {
            for (Map.Entry<String, byte[]> entry : files.entrySet()) write(zip, entry.getKey(), entry.getValue());
        }
        return data.toByteArray();
    }

    private static void write(ZipOutputStream zip, String name, byte[] data) throws IOException {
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

    private static void check(boolean valid, String message) throws IOException {
        if (!valid) throw new IOException(message);
    }
}
