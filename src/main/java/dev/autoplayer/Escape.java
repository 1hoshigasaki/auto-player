package dev.autoplayer;

import net.minecraft.client.player.LocalPlayer;

/** A way out of the water. */
interface Escape {
    /** Returns a message when finished, successfully or not. */
    String tick(LocalPlayer p);
    void stop();
}
