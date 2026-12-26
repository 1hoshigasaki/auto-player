package dev.autoplayer.core;

import java.util.Map;

/** Something on the client that takes many ticks and ends with an answer, unlike a Job, which only ends with a message. Refuses with IllegalArgumentException. */
public interface Errand {
    /** Null while it runs. */
    Map<String,Object> tick();
    /** Goes on although the player burns or a screen is open. In a rocket there is nothing better to do. */
    default boolean tough() { return false; }
    /** Lets go of all keys. Called when it ends, however it ends. */
    default void end() {}

    /** A step that only the server can do. Null until it has answered, and throws when it refused. */
    interface Ask { Map<String,Object> of(Command step); }
}
