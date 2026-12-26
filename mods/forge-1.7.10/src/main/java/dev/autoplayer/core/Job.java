package dev.autoplayer.core;

/** Something that takes many ticks. */
interface Job {
    /** Null while it runs, then a message, whether it worked or not. */
    String tick();
    String name();
}
