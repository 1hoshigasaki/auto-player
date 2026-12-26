package dev.autoplayer;

import net.minecraft.network.FriendlyByteBuf;
import net.minecraft.resources.ResourceLocation;
import net.minecraft.server.level.ServerPlayer;
import net.minecraftforge.api.distmarker.Dist;
import net.minecraftforge.fml.loading.FMLEnvironment;
import net.minecraftforge.network.NetworkDirection;
import net.minecraftforge.network.NetworkRegistry;
import net.minecraftforge.network.PacketDistributor;
import net.minecraftforge.network.simple.SimpleChannel;
import java.util.Map;
import java.util.Optional;

/** Carries typed bridge commands between the bot's client and a private server on the same PC. */
final class Link {
    /** hello, result, broke to the client. */
    record Notice(String kind,String json) {}
    /** One command, or cancel. */
    record Order(Command command,String dimension) {}

    private static final String VERSION = "1";
    // Accept players and servers without this mod, so spectators need nothing special.
    private static final SimpleChannel CHANNEL = NetworkRegistry.newSimpleChannel(
            new ResourceLocation("autoplayer","link"),() -> VERSION,
            NetworkRegistry.acceptMissingOr(VERSION),NetworkRegistry.acceptMissingOr(VERSION));

    static void register() {
        CHANNEL.registerMessage(0,Notice.class,
                (m,b) -> { b.writeUtf(m.kind); b.writeUtf(m.json,262144); },
                b -> new Notice(b.readUtf(),b.readUtf(262144)),
                (m,context) -> {
                    context.get().enqueueWork(() -> { if (FMLEnvironment.dist==Dist.CLIENT) ClientBridge.receive(m); });
                    context.get().setPacketHandled(true);
                },Optional.of(NetworkDirection.PLAY_TO_CLIENT));
        CHANNEL.registerMessage(1,Order.class,Link::write,Link::read,
                (m,context) -> {
                    var sender = context.get().getSender();
                    context.get().enqueueWork(() -> Host.receive(sender,m));
                    context.get().setPacketHandled(true);
                },Optional.of(NetworkDirection.PLAY_TO_SERVER));
    }
    private static void write(Order order,FriendlyByteBuf b) {
        var c = order.command;
        b.writeUtf(c.action());
        b.writeUtf(order.dimension);
        b.writeInt(c.x());
        b.writeInt(c.y());
        b.writeInt(c.z());
        b.writeUtf(c.block());
        b.writeVarInt(c.count());
        b.writeUtf(c.side());
    }
    private static Order read(FriendlyByteBuf b) {
        String action = b.readUtf(32), dimension = b.readUtf(200);
        int x = b.readInt(), y = b.readInt(), z = b.readInt();
        return new Order(new Command(action,"",x,y,z,b.readUtf(2000),b.readVarInt(),b.readUtf(8)),dimension);
    }
    static void toServer(Command command,String dimension) { CHANNEL.sendToServer(new Order(command,dimension)); }
    static void toBot(ServerPlayer bot,String kind,Map<String,Object> data) {
        CHANNEL.send(PacketDistributor.PLAYER.with(() -> bot),new Notice(kind,Catalog.JSON.toJson(data)));
    }
}
