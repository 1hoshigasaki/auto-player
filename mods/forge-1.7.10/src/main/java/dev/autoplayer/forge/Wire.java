/*
 * Built against the jars of pack 2.9.3, never run in the game. docs/gtnh-bridge.md lists what to check.
 */
package dev.autoplayer.forge;

import cpw.mods.fml.common.network.ByteBufUtils;
import cpw.mods.fml.common.network.NetworkRegistry;
import cpw.mods.fml.common.network.simpleimpl.IMessage;
import cpw.mods.fml.common.network.simpleimpl.IMessageHandler;
import cpw.mods.fml.common.network.simpleimpl.MessageContext;
import cpw.mods.fml.common.network.simpleimpl.SimpleNetworkWrapper;
import cpw.mods.fml.relauncher.Side;
import dev.autoplayer.core.Command;
import io.netty.buffer.ByteBuf;
import net.minecraft.entity.player.EntityPlayerMP;
import java.nio.charset.StandardCharsets;

/** Carries typed commands from the bot's client to its private server, and answers back. The same way in single-player. */
final class Wire {
    private static final SimpleNetworkWrapper NET = NetworkRegistry.INSTANCE.newSimpleChannel("autoplayer");

    public static final class Order implements IMessage {
        Command command;
        int dimension;
        public Order() {}
        Order(Command command,int dimension) { this.command = command; this.dimension = dimension; }
        @Override public void toBytes(ByteBuf b) {
            ByteBufUtils.writeUTF8String(b,command.action);
            ByteBufUtils.writeUTF8String(b,command.block);
            ByteBufUtils.writeUTF8String(b,command.side);
            ByteBufUtils.writeUTF8String(b,command.kind);
            ByteBufUtils.writeUTF8String(b,command.note);
            b.writeBoolean(command.placed);
            for (int n : new int[]{command.x,command.y,command.z,command.count,command.depth,dimension}) b.writeInt(n);
        }
        @Override public void fromBytes(ByteBuf b) {
            String action = ByteBufUtils.readUTF8String(b), block = ByteBufUtils.readUTF8String(b), side = ByteBufUtils.readUTF8String(b);
            String kind = ByteBufUtils.readUTF8String(b), note = ByteBufUtils.readUTF8String(b);
            boolean placed = b.readBoolean();
            command = new Command(action,b.readInt(),b.readInt(),b.readInt(),block,b.readInt(),side,b.readInt(),kind,note,placed);
            dimension = b.readInt();
        }
    }
    /** hello, result or census, with JSON. */
    public static final class Notice implements IMessage {
        String kind, json;
        public Notice() {}
        Notice(String kind,String json) { this.kind = kind; this.json = json; }
        // writeUTF8String refuses more than 16383 bytes, and a full network or a census is longer.
        @Override public void toBytes(ByteBuf b) {
            byte[] text = json.getBytes(StandardCharsets.UTF_8);
            ByteBufUtils.writeUTF8String(b,kind);
            b.writeInt(text.length);
            b.writeBytes(text);
        }
        @Override public void fromBytes(ByteBuf b) {
            kind = ByteBufUtils.readUTF8String(b);
            byte[] text = new byte[Math.max(0,Math.min(b.readInt(),b.readableBytes()))];
            b.readBytes(text);
            json = new String(text,StandardCharsets.UTF_8);
        }
    }
    /** Both run on a network thread in 1.7.10, so they only put the message into a queue for the next tick. */
    public static final class AtServer implements IMessageHandler<Order,IMessage> {
        @Override public IMessage onMessage(Order order,MessageContext context) {
            EntityPlayerMP from = context.getServerHandler().playerEntity;
            Host.receive(from,order);
            return null;
        }
    }
    public static final class AtClient implements IMessageHandler<Notice,IMessage> {
        @Override public IMessage onMessage(Notice notice,MessageContext context) {
            ClientBridge.receive(notice);
            return null;
        }
    }
    static void register() {
        NET.registerMessage(AtServer.class,Order.class,0,Side.SERVER);
        NET.registerMessage(AtClient.class,Notice.class,1,Side.CLIENT);
    }
    static void toServer(Command command,int dimension) { NET.sendToServer(new Order(command,dimension)); }
    static void toBot(EntityPlayerMP bot,String kind,Object data) { NET.sendTo(new Notice(kind,dev.autoplayer.core.Json.write(data)),bot); }
}
