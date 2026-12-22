package dev.autoplayer;

import com.mojang.logging.LogUtils;
import net.minecraftforge.api.distmarker.Dist;
import net.minecraftforge.fml.common.Mod;
import net.minecraftforge.fml.loading.FMLEnvironment;
import org.slf4j.Logger;

@Mod("autoplayer")
public final class AutoPlayer {
    static final Logger LOG = LogUtils.getLogger();

    public AutoPlayer() {
        Link.register();
        if (FMLEnvironment.dist == Dist.DEDICATED_SERVER) Host.start();
        if (FMLEnvironment.dist == Dist.CLIENT) ClientBridge.start();
    }
}
