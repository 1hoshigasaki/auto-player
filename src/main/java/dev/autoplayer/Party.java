package dev.autoplayer;

import dev.ftb.mods.ftbteams.api.FTBTeamsAPI;
import net.minecraft.server.level.ServerPlayer;
import static dev.autoplayer.Workshop.check;

/** The party of the bot. FTB Quests copies the progress of the bot into it, and every member sees that. */
final class Party {
    static String invite(ServerPlayer p,ServerPlayer guest) {
        check(FTBTeamsAPI.api().isManagerLoaded(),"FTB Teams is not ready");
        var manager = FTBTeamsAPI.api().getManager();
        var commands = p.server.getCommands();
        var source = p.createCommandSourceStack();
        if (!manager.getTeamForPlayer(p).orElseThrow().isPartyTeam())
            commands.performPrefixedCommand(source,"ftbteams party create Auto Player");
        var team = manager.getTeamForPlayer(p).orElseThrow();
        check(team.isPartyTeam(),"Could not open a party");
        if (team.getMembers().contains(guest.getUUID())) return "already a member";
        String name = guest.getGameProfile().getName();
        check(name.matches("[A-Za-z0-9_]{1,16}"),"Unusual player name");
        return commands.performPrefixedCommand(source,"ftbteams party invite "+name)>0 ? "invited" : "not invited";
    }

    /** Another Auto Player accepts by itself. */
    static String join(ServerPlayer p,ServerPlayer mate) {
        String asked = invite(p,mate);
        if (asked.equals("already a member")) return asked;
        var team = FTBTeamsAPI.api().getManager().getTeamForPlayer(p).orElseThrow();
        p.server.getCommands().performPrefixedCommand(mate.createCommandSourceStack(),"ftbteams party join "+team.getShortName());
        return team.getMembers().contains(mate.getUUID()) ? "joined" : "not joined";
    }
}
