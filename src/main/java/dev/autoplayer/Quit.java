package dev.autoplayer;

import net.minecraftforge.fml.loading.FMLPaths;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;

/**
 * Lets a local script ask the bot's game or its private server to save and quit, as the Quit button and the stop command do.
 * The request is a file named stop.request in the game folder. Only the bot's own instance and server look for it.
 */
final class Quit {
    private final Path file;
    private int ticks;

    Quit() { this(FMLPaths.GAMEDIR.get()); }
    Quit(Path folder) {
        file = folder.resolve("stop.request");
        taken();  // A leftover from last time must not close a fresh game.
    }
    /** True once for each request. Looks at the disk once a second. */
    boolean requested() { return ++ticks%20==0 && taken(); }

    private boolean taken() {
        try { return Files.deleteIfExists(file); }
        catch (IOException e) { return false; }
    }
}
