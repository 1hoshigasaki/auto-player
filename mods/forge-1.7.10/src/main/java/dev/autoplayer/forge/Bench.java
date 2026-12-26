package dev.autoplayer.forge;

import com.cleanroommc.modularui.widgets.slot.ModularSlot;
import dev.autoplayer.core.Fitting;
import gregtech.common.items.armor.MechArmorBase;
import gregtech.common.tileentities.machines.basic.MTEModificationTable;
import net.minecraft.client.Minecraft;
import net.minecraft.entity.player.InventoryPlayer;
import net.minecraft.inventory.Container;
import net.minecraft.inventory.Slot;
import net.minecraft.item.ItemStack;
import java.util.ArrayList;
import java.util.List;

/** The screen of the Modification Table, with real clicks. The mod switches the slots on and off only on the client, so this has to happen here. */
final class Bench implements Fitting.Table {
    private static final int ARMOR = 3;
    private final Minecraft mc = Minecraft.getMinecraft();
    private final GameBody body;
    private final int x, y, z;
    /** Places of the screen in the order of Fitting, and slots of the bag by their number there. */
    private final List<Slot> places = new ArrayList<>();
    private final Slot[] bag = new Slot[36];
    private Container screen;
    private Slot armor;

    Bench(GameBody body,int x,int y,int z) { this.body = body; this.x = x; this.y = y; this.z = z; }
    @Override public void open() {
        // An empty hand or the armor itself: a wrench or a screwdriver would do something else to the table.
        Grip grip = new Grip(body);
        for (String side : new String[]{"up","north","south","west","east"}) if (grip.block(x,y,z,side)) return;
        throw new IllegalArgumentException("Table must be visible and within reach");
    }
    @Override public boolean ready() {
        Container now = body.player.openContainer;
        if (now==body.player.inventoryContainer) return false;
        if (screen==now) return true;
        places.clear();
        Slot[] found = new Slot[ARMOR+5*MTEModificationTable.AUGMENT_CATEGORY_COUNT];
        for (Object o : now.inventorySlots) {
            Slot s = (Slot) o;
            if (s.inventory instanceof InventoryPlayer || s instanceof ModularSlot && ModularSlot.isPlayerSlot((ModularSlot) s)) { if (s.getSlotIndex()<36) bag[s.getSlotIndex()] = s; }
            else if (s instanceof ModularSlot) {
                // The table has two boxes: three places for armor, frame and core, and twenty for augments.
                int size = ((ModularSlot) s).getItemHandler().getSlots(), i = s.getSlotIndex();
                if (size==ARMOR && i<ARMOR) found[i] = s;
                else if (ARMOR+i<found.length) found[ARMOR+i] = s;
            }
        }
        for (Slot s : found) if (s==null) return false;
        for (Slot s : bag) if (s==null) return false;
        for (Slot s : found) places.add(s);
        armor = found[0];
        screen = now;
        return true;
    }
    @Override public void shut() { if (body.player.openContainer!=body.player.inventoryContainer) body.player.closeScreen(); }
    @Override public int places() { return places.size(); }
    @Override public String at(int place) { ItemStack s = places.get(place).getStack(); return s==null ? null : Names.of(s); }
    private ItemStack stack(int slot) { return screen==null ? body.player.inventory.mainInventory[slot] : bag[slot].getStack(); }
    @Override public int find(String item) { for (int i=0;i<36;i++) if (Names.same(stack(i),item)) return i; return -1; }
    @Override public int free() { for (int i=0;i<36;i++) if (stack(i)==null) return i; return -1; }
    @Override public boolean fits(int place,int slot) {
        Slot s = places.get(place);
        return armor.getStack()!=null && armor.getStack().getItem() instanceof MechArmorBase && s.func_111238_b() && s.isItemValid(stack(slot));
    }
    @Override public boolean takes(int place) { return places.get(place).canTakeStack(body.player); }
    private void click(Slot s) { mc.playerController.windowClick(screen.windowId,s.slotNumber,0,0,body.player); }
    @Override public void clickPlace(int place) { click(places.get(place)); }
    @Override public void clickBag(int slot) { click(bag[slot]); }
    @Override public boolean carries() { return body.player.inventory.getItemStack()!=null; }
}
