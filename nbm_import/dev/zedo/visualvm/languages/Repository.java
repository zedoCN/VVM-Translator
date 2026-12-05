package dev.zedo.visualvm.languages;

import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

final class Repository {
    static final String DEFAULT_INDEX = "https://raw.githubusercontent.com/zedoCN/VVM-Translator/master/languages.json";

    static final class Release {
        final String locale;
        final String name;
        final String version;
        final URL url;
        final String checksum;

        Release(Map<?, ?> entry) throws IOException {
            locale = Overlay.string(entry.get("locale"));
            name = Overlay.string(entry.get("name"));
            version = Overlay.string(entry.get("version"));
            url = address(Overlay.string(entry.get("url")));
            checksum = Overlay.string(entry.get("sha256"));
            if (!Overlay.validLocale(locale) || name.trim().isEmpty() || version.trim().isEmpty()
                    || !checksum.matches("[0-9a-f]{64}")) throw new IOException("Invalid language release metadata.");
        }
    }

    static URL address(String text) throws IOException {
        URL url = new URL(text);
        String host = url.getHost();
        boolean local = "127.0.0.1".equals(host) || "localhost".equalsIgnoreCase(host) || "[::1]".equals(host);
        if ((!"https".equals(url.getProtocol()) && !(local && "http".equals(url.getProtocol())))
                || host.isEmpty() || url.getUserInfo() != null || url.getRef() != null) {
            throw new IOException("Enter an HTTPS URL for the language index or a loopback HTTP URL for testing.");
        }
        return url;
    }

    static List<Release> check(String location, String visualvm) throws IOException {
        Map<?, ?> index = Overlay.json(fetch(address(location), 512 * 1024));
        if (!"1".equals(String.valueOf(index.get("schema"))) || !(index.get("releases") instanceof List)) {
            throw new IOException("Unsupported language repository index.");
        }
        List<Release> releases = new ArrayList<>();
        Set<String> locales = new HashSet<>();
        for (Object item : (List<?>) index.get("releases")) {
            Map<?, ?> entry = Overlay.object(item);
            if (!visualvm.equals(entry.get("visualvm"))) continue;
            Release release = new Release(entry);
            if (!locales.add(release.locale)) throw new IOException("Duplicate locale in the language index: " + release.locale);
            releases.add(release);
        }
        return releases;
    }

    static Path download(Release release, Path storage) throws IOException {
        Path result = storage.resolve(release.locale + "-" + release.checksum + ".vvm-lang");
        if (Files.isRegularFile(result, java.nio.file.LinkOption.NOFOLLOW_LINKS)
                && Files.size(result) <= Overlay.MAX_ARCHIVE
                && release.checksum.equals(Overlay.sha256(Overlay.readFile(result)))) {
            return result;
        }
        byte[] data = fetch(release.url, 32 * 1024 * 1024);
        if (!release.checksum.equals(Overlay.sha256(data))) throw new IOException("The language download checksum does not match.");
        Files.createDirectories(storage);
        Path staged = Files.createTempFile(storage, ".partial-", ".vvm-lang");
        try {
            Files.write(staged, data);
            Files.move(staged, result, StandardCopyOption.REPLACE_EXISTING);
        } finally {
            Files.deleteIfExists(staged);
        }
        return result;
    }

    private static byte[] fetch(URL url, int limit) throws IOException {
        for (int redirects = 0; redirects < 6; redirects++) {
            HttpURLConnection connection = (HttpURLConnection) url.openConnection();
            try {
                connection.setInstanceFollowRedirects(false);
                connection.setConnectTimeout(10000);
                connection.setReadTimeout(20000);
                connection.setRequestProperty("User-Agent", "VVM-Translator");
                int status = connection.getResponseCode();
                if (status >= 300 && status < 400 && connection.getHeaderField("Location") != null) {
                    URL next = address(new URL(url, connection.getHeaderField("Location")).toExternalForm());
                    if ("https".equals(url.getProtocol()) && !"https".equals(next.getProtocol())) {
                        throw new IOException("The language server redirected HTTPS to HTTP.");
                    }
                    url = next;
                } else {
                    if (status != 200) throw new IOException("Language server returned HTTP " + status + ".");
                    try (InputStream input = connection.getInputStream()) {
                        return Overlay.read(input, limit);
                    }
                }
            } finally {
                connection.disconnect();
            }
        }
        throw new IOException("Too many redirects from the language server.");
    }
}
