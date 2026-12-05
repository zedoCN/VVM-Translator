package dev.zedo.visualvm.languages;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.concurrent.TimeUnit;

/** Waits for the old VisualVM profile to close before running its launcher again. */
public final class Relaunch {
    private Relaunch() {}

    public static void main(String[] args) throws IOException, InterruptedException {
        Path lock = Paths.get(args[0], "lock");
        long deadline = System.nanoTime() + TimeUnit.MINUTES.toNanos(2);
        while (Files.exists(lock)) {
            if (System.nanoTime() >= deadline) return;
            Thread.sleep(150);
        }
        new ProcessBuilder(args[1], "--userdir", args[0], "--cachedir", args[2], "--jdkhome", args[3])
                .redirectErrorStream(true).redirectOutput(ProcessBuilder.Redirect.INHERIT).start();
    }
}
