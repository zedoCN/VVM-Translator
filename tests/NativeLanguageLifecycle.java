package dev.zedo.visualvm.languages;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.nio.file.StandardCopyOption;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;
import org.netbeans.updater.UpdaterInternal;

public final class NativeLanguageLifecycle {
    private static final String OPTIONAL = "modules/review-optional.jar";

    public static void main(String[] arguments) throws Exception {
        Path profile = Paths.get(arguments[0]);
        List<Path> clusters = Arrays.asList(Paths.get(arguments[1]), Paths.get(arguments[2]));
        Path legacy = Paths.get(arguments[3]);
        Path manager = Paths.get(arguments[4]);
        Path managerUpgrade = Paths.get(arguments[5]);
        Path german = Paths.get(arguments[6]);
        Path optional = Paths.get(arguments[7]);
        Path changedOptional = Paths.get(arguments[8]);
        Path backup = profile.getParent().resolve("backup");
        Path update = profile.getParent().resolve("language-update.nbm");

        install(profile, legacy);
        Process exporter = new ProcessBuilder(arguments[9], arguments[10], "backup-legacy", arguments[11],
                backup.toString(), "--userdir", profile.toString()).inheritIO().start();
        require(exporter.waitFor() == 0, "Could not export the legacy installation");
        install(profile, manager);
        Overlay overlay = new Overlay(profile, clusters);
        Path savedJapanese = backup.resolve("visualvm-" + overlay.visualvmVersion() + "-legacy-ja.vvm-lang");
        require(Files.isRegularFile(savedJapanese), "The legacy language was not backed up");
        if (!System.getProperty("os.name").startsWith("Windows")) {
            require(overlay.languages().equals(Collections.singleton("ja")), "Legacy locale was lost");
        }
        Overlay.Import adoption = overlay.prepare(savedJapanese, update, null, null);
        require(adoption.changes > 0 && adoption.module.endsWith(".ja"), "Legacy locale did not migrate");
        install(profile, update);
        Path germanModule = profile.resolve("modules/dev-zedo-visualvm-languages-de.jar");
        Path japaneseModule = profile.resolve("modules/dev-zedo-visualvm-languages-ja.jar");
        require(Files.isRegularFile(japaneseModule), "Japanese did not become its own module");

        String checksum = Overlay.sha256(Files.readAllBytes(german));
        Overlay.Import initialGerman = new Overlay(profile, clusters).prepare(german, update, checksum, "de");
        require(initialGerman.deferred.equals(Collections.singleton(OPTIONAL)), "Missing plugin was not deferred");
        install(profile, update);
        byte[] japaneseBefore = Files.readAllBytes(japaneseModule);
        byte[] germanBefore = Files.readAllBytes(germanModule);
        install(profile, managerUpgrade);
        overlay = new Overlay(profile, clusters);
        require(overlay.languages().containsAll(Arrays.asList("de", "ja")), "Manager upgrade lost an installed locale");
        require(Arrays.equals(japaneseBefore, Files.readAllBytes(japaneseModule)), "Manager replaced Japanese");
        require(Arrays.equals(germanBefore, Files.readAllBytes(germanModule)), "Manager replaced German");
        require(overlay.hasDownload("de", checksum), "Installed pack should be current");

        Path plugin = profile.resolve(OPTIONAL);
        Files.copy(changedOptional, plugin);
        require(!overlay.hasDownload("de", checksum), "A newly present plugin should enable reimport");
        try {
            overlay.prepare(german, update, checksum, "de");
            throw new AssertionError("Accepted old translations for a changed plugin");
        } catch (IOException error) {
            require(error.getMessage().contains("Source text changed"), error.getMessage());
        }
        Files.copy(optional, plugin, StandardCopyOption.REPLACE_EXISTING);
        Overlay.Import updatedGerman = overlay.prepare(german, update, checksum, "de");
        require(updatedGerman.changes > 0 && updatedGerman.deferred.isEmpty(), "Compatible plugin translations were not installed");
        install(profile, update);
        require(new Overlay(profile, clusters).hasDownload("de", checksum), "Language update did not become current");
        require(Arrays.equals(japaneseBefore, Files.readAllBytes(japaneseModule)), "Updating German changed Japanese");
        System.out.println("Native manager upgrade, legacy adoption, optional plugin validation and independent updates passed.");
    }

    private static void install(Path profile, Path artifact) throws Exception {
        Path directory = profile.resolve("update/download");
        Files.createDirectories(directory);
        Path staged = directory.resolve(artifact.getFileName());
        Files.copy(artifact, staged, StandardCopyOption.REPLACE_EXISTING);
        UpdaterInternal.update(Collections.singleton(staged.toFile()), event -> {}, "visualvm");
        require(Files.notExists(staged), "Updater did not consume " + staged);
    }

    private static void require(boolean test, String message) {
        if (!test) throw new AssertionError(message);
    }
}
