package dev.autoplayer;

import dev.ftb.mods.ftbchunks.api.FTBChunksAPI;
import dev.ftb.mods.ftblibrary.math.ChunkDimPos;
import net.minecraft.server.level.ServerPlayer;
import net.minecraftforge.fml.ModList;
import java.util.Map;
import static dev.autoplayer.Workshop.check;

/** Claims a chunk and keeps it loaded while the bot is online, like a click on the FTB Chunks map. The limits of the pack apply. */
final class Land {
    static boolean here() { return ModList.get().isLoaded("ftbchunks"); }

    static Map<String,Object> keep(ServerPlayer p,Command c) {
        check(here(),"FTB Chunks is not installed");
        var api = FTBChunksAPI.api();
        check(api.isManagerLoaded(),"FTB Chunks is not ready yet");
        var spot = new ChunkDimPos(p.level().dimension(),c.x()>>4,c.z()>>4);
        var manager = api.getManager();
        var team = manager.getOrCreateData(p);
        var source = p.createCommandSourceStack();
        var known = manager.getChunk(spot);
        String problem = "";
        if (known==null) {
            var result = team.claim(source,spot,false);
            if (!result.isSuccess()) problem = result.getResultId();
        }
        else check(known.getTeamData().getTeam().getId().equals(team.getTeam().getId()),"This chunk belongs to someone else");
        known = manager.getChunk(spot);
        if (problem.isEmpty() && !known.isForceLoaded()) {
            var result = team.forceLoad(source,spot,false);
            if (!result.isSuccess()) problem = result.getResultId();
        }
        known = manager.getChunk(spot);
        return Map.of("loaded",known!=null && known.isForceLoaded(),"problem",problem,
                "used",team.getForceLoadedChunks().size(),"most",team.getMaxForceLoadChunks());
    }
}
