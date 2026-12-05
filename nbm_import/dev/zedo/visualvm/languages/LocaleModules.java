package dev.zedo.visualvm.languages;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.math.BigInteger;
import java.nio.charset.StandardCharsets;
import java.nio.file.DirectoryStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.Locale;
import java.util.Map;
import java.util.Properties;
import java.util.Set;
import java.util.jar.Attributes;
import java.util.jar.Manifest;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.zip.CRC32;
import java.util.zip.ZipOutputStream;
import javax.xml.parsers.DocumentBuilderFactory;
import javax.xml.parsers.ParserConfigurationException;
import org.w3c.dom.Element;
import org.w3c.dom.NodeList;
import org.xml.sax.SAXException;

final class LocaleModules {
    static final String MODULE = "dev.zedo.visualvm.languages";
    static final String STEM = MODULE.replace('.', '-');
    private static final String PACKAGE = "dev/zedo/visualvm/languages/";
    private static final String PROPERTIES = PACKAGE + "language.properties";
    private static final String MANIFEST = "META-INF/MANIFEST.MF";
    private static final String VERSION = "OpenIDE-Module-Specification-Version";
    private static final Pattern LOCALE_JAR = Pattern.compile(
            "(?:core|lib|modules)/locale/[A-Za-z0-9][A-Za-z0-9_.-]*?_([a-z]{2,3}(?:_[A-Z]{2}|_[0-9]{3})?)\\.jar");
    private static final String HEADER = "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n";
    private final Path userdir;

    LocaleModules(Path userdir) { this.userdir = userdir; }

    static String codeName(String locale) { return MODULE + "." + locale.toLowerCase(Locale.ROOT); }

    Set<String> languages() throws IOException {
        Set<String> result = new java.util.TreeSet<>();
        Map<String, Set<Long>> trackedChecksums = trackedFiles(MODULE, true);
        for (String file : trackedChecksums.keySet()) {
            String code = localeOf(file);
            if (code != null && !result.contains(code) && hasTrustedFile(file, trackedChecksums)) result.add(code);
        }
        Path modules = userdir.resolve("modules");
        if (Files.isDirectory(modules)) {
            try (DirectoryStream<Path> jars = Files.newDirectoryStream(modules, STEM + "-*.jar")) {
                for (Path jar : jars) {
                    String filename = jar.getFileName().toString();
                    String suffix = filename.substring(STEM.length() + 1, filename.length() - 4);
                    String[] parts = suffix.split("_", 2);
                    String code = parts.length == 1 ? parts[0] : parts[0] + "_" + parts[1].toUpperCase(Locale.ROOT);
                    if (Overlay.validLocale(code) && !trackedFiles(codeName(code), false).isEmpty()) result.add(code);
                }
            }
        }
        return result;
    }

    Properties state(String locale) throws IOException {
        Path marker = marker(locale);
        if (Files.notExists(marker)) return new Properties();
        Map<String, byte[]> archive = Overlay.unzip(Overlay.readFile(ownedFile(marker)));
        byte[] bytes = archive.get(PROPERTIES);
        return bytes == null ? new Properties() : Overlay.properties(bytes);
    }

    Map<String, byte[]> ownedJars(String locale) throws IOException {
        Map<String, byte[]> result = new LinkedHashMap<>();
        Map<String, Set<Long>> nativeFiles = trackedFiles(codeName(locale), false);
        Map<String, Set<Long>> legacy = trackedFiles(MODULE, true);
        Set<String> names = new LinkedHashSet<>(nativeFiles.keySet());
        names.addAll(legacy.keySet());
        for (String name : names) {
            if (!locale.equals(localeOf(name))) continue;
            Path path = userdir.resolve(name);
            if (Files.notExists(path, java.nio.file.LinkOption.NOFOLLOW_LINKS)) continue;
            byte[] data = Overlay.readFile(ownedFile(path));
            Set<Long> checksums = nativeFiles.getOrDefault(name, legacy.get(name));
            Overlay.check(checksums.contains(crc(data)), "A managed locale JAR was modified: " + name);
            result.put(name, data);
        }
        return result;
    }

    Path marker(String locale) {
        return userdir.resolve("modules/" + codeName(locale).replace('.', '-') + ".jar");
    }

    void writeNbm(Path output, String locale, String visualvm, String dependency,
                  Map<String, byte[]> languageJars, Properties state) throws IOException {
        String module = codeName(locale);
        String stem = module.replace('.', '-');
        String modulePath = "modules/" + stem + ".jar";
        String name = "VisualVM Language (" + locale + ")";
        String version = nextVersion(locale);
        Map<String, String> attributes = new LinkedHashMap<>();
        attributes.put("Manifest-Version", "1.0");
        attributes.put("OpenIDE-Module", module);
        attributes.put("OpenIDE-Module-Name", name);
        attributes.put("OpenIDE-Module-Display-Category", "Localization");
        attributes.put(VERSION, version);
        attributes.put("OpenIDE-Module-Module-Dependencies", dependency);
        attributes.put("OpenIDE-Module-Short-Description", "VisualVM " + visualvm + " translations");
        attributes.put("AutoUpdate-Show-In-Client", "true");
        Manifest manifest = new Manifest();
        Attributes manifestAttributes = manifest.getMainAttributes();
        attributes.forEach(manifestAttributes::putValue);
        ByteArrayOutputStream manifestData = new ByteArrayOutputStream();
        manifest.write(manifestData);
        Map<String, byte[]> marker = new LinkedHashMap<>();
        marker.put(MANIFEST, manifestData.toByteArray());
        marker.put(PROPERTIES, Overlay.store(state));
        try (ZipOutputStream zip = new ZipOutputStream(Files.newOutputStream(output))) {
            Overlay.write(zip, "Info/info.xml", infoXml(module, attributes));
            Overlay.write(zip, "netbeans/config/Modules/" + stem + ".xml", configXml(module, modulePath));
            Overlay.write(zip, "netbeans/" + modulePath, Overlay.zip(marker));
            for (Map.Entry<String, byte[]> item : languageJars.entrySet()) {
                Overlay.write(zip, "netbeans/" + item.getKey(), item.getValue());
            }
        }
    }

    private String nextVersion(String locale) throws IOException {
        Path file = marker(locale);
        if (Files.notExists(file)) return "1.0";
        Map<String, byte[]> archive = Overlay.unzip(Overlay.readFile(ownedFile(file)));
        byte[] bytes = archive.get(MANIFEST);
        Overlay.check(bytes != null, "Existing language module is missing its manifest: " + locale);
        Manifest manifest = new Manifest(new java.io.ByteArrayInputStream(bytes));
        Attributes attributes = manifest.getMainAttributes();
        String version = attributes.getValue(VERSION);
        Overlay.check(codeName(locale).equals(attributes.getValue("OpenIDE-Module"))
                      && version != null && version.matches("[0-9]+(?:\\.[0-9]+)*"), "Invalid installed language module: " + locale);
        int split = version.lastIndexOf('.') + 1;
        return version.substring(0, split) + new BigInteger(version.substring(split)).add(BigInteger.ONE);
    }

    private static byte[] infoXml(String module, Map<String, String> attributes) {
        StringBuilder xml = new StringBuilder(HEADER);
        xml.append("<!DOCTYPE module PUBLIC \"-//NetBeans//DTD Autoupdate Module Info 2.5//EN\" ")
           .append("\"http://www.netbeans.org/dtds/autoupdate-info-2_5.dtd\">\n")
           .append("<module codenamebase=\"").append(module)
           .append("\" distribution=\"\" downloadsize=\"0\" needsrestart=\"true\" global=\"false\"><manifest");
        attributes.forEach((key, value) -> {
            if (!"Manifest-Version".equals(key)) xml.append(' ').append(key).append("=\"")
                    .append(value.replace("&", "&amp;").replace("\"", "&quot;").replace("<", "&lt;")).append('"');
        });
        return xml.append("/></module>\n").toString().getBytes(StandardCharsets.UTF_8);
    }

    private static byte[] configXml(String module, String modulePath) {
        String xml = HEADER + "<!DOCTYPE module PUBLIC \"-//NetBeans//DTD Module Status 1.0//EN\" "
                + "\"http://www.netbeans.org/dtds/module-status-1_0.dtd\">\n"
                + "<module name=\"" + module + "\"><param name=\"autoload\">false</param>"
                + "<param name=\"eager\">false</param><param name=\"enabled\">true</param>"
                + "<param name=\"jar\">" + modulePath + "</param><param name=\"reloadable\">false</param></module>\n";
        return xml.getBytes(StandardCharsets.UTF_8);
    }

    private Map<String, Set<Long>> trackedFiles(String module, boolean history) throws IOException {
        Path path = userdir.resolve("update_tracking/" + module.replace('.', '-') + ".xml");
        Map<String, Set<Long>> files = new LinkedHashMap<>();
        if (Files.notExists(path)) return files;
        DocumentBuilderFactory factory = DocumentBuilderFactory.newInstance();
        try (InputStream input = Files.newInputStream(ownedFile(path))) {
            factory.setFeature("http://apache.org/xml/features/disallow-doctype-decl", true);
            Element root = factory.newDocumentBuilder().parse(input).getDocumentElement();
            Overlay.check("module".equals(root.getTagName()) && module.equals(root.getAttribute("codename")),
                          "Invalid update tracking: " + path.getFileName());
            NodeList versions = root.getElementsByTagName("module_version");
            for (int i = 0; i < versions.getLength(); i++) {
                Element version = (Element) versions.item(i);
                if (!history && !"true".equals(version.getAttribute("last"))) continue;
                NodeList candidates = version.getElementsByTagName("file");
                for (int j = 0; j < candidates.getLength(); j++) {
                    Element file = (Element) candidates.item(j);
                    String name = file.getAttribute("name").replace('\\', '/');
                    if (localeOf(name) != null) {
                        files.computeIfAbsent(name, key -> new LinkedHashSet<>()).add(Long.parseLong(file.getAttribute("crc")));
                    }
                }
            }
        } catch (ParserConfigurationException | SAXException | NumberFormatException error) {
            throw new IOException("Could not read update tracking: " + path.getFileName(), error);
        }
        return files;
    }

    private static String localeOf(String path) {
        Matcher match = LOCALE_JAR.matcher(path);
        return match.matches() ? match.group(1) : null;
    }

    private boolean hasTrustedFile(String name, Map<String, Set<Long>> checksums) throws IOException {
        Path file = userdir.resolve(name);
        return Files.isRegularFile(file) && checksums.get(name).contains(crc(Overlay.readFile(ownedFile(file))));
    }

    private Path ownedFile(Path path) throws IOException {
        Overlay.check(path.startsWith(userdir) && path.toRealPath().equals(path), "Unexpected installed file: " + path);
        return path;
    }

    private static long crc(byte[] data) {
        CRC32 crc = new CRC32();
        crc.update(data);
        return crc.getValue();
    }
}
