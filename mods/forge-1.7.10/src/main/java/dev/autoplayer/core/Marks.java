package dev.autoplayer.core;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;

/** Tells items apart that differ only in their NBT, and writes what the planner has to know about an item. Defaults are left out, so the export stays small. */
public final class Marks {
    /** Wear, charge and the chosen mode change with use. The item stays the same. */
    private static final Set<String> WORN = new HashSet<>(Arrays.asList("/GT.ToolStats/Damage","/GT.ToolStats/Mode","/GT.ItemCharge","/InfiTool/Damage","/charge"));
    private static final int STACK = 64;

    /** Ten letters in braces, or nothing for an item without NBT of its own. Compounds are maps, lists are lists, the rest is text. */
    public static String of(Map<String,?> tag) {
        Object plain = tag==null ? null : clean("",tag);
        if (plain==null || ((Map<?,?>) plain).isEmpty()) return "";
        try {
            byte[] hash = MessageDigest.getInstance("SHA-1").digest(Json.write(plain).getBytes(StandardCharsets.UTF_8));
            StringBuilder text = new StringBuilder("{");
            for (int i=0;i<5;i++) text.append(String.format("%02x",hash[i]));
            return text.append('}').toString();
        } catch (java.security.NoSuchAlgorithmException e) { throw new IllegalStateException(e); }
    }
    /** The game keeps the keys in no fixed order, so sort them. */
    private static Object clean(String path,Object value) {
        if (value instanceof Map) {
            Map<String,Object> all = new TreeMap<>();
            for (Map.Entry<?,?> e : ((Map<?,?>) value).entrySet()) {
                String at = path+"/"+e.getKey();
                if (!WORN.contains(at)) all.put(String.valueOf(e.getKey()),clean(at,e.getValue()));
            }
            return all;
        }
        if (value instanceof List) {
            List<Object> all = new ArrayList<>();
            for (Object part : (List<?>) value) all.add(clean(path+"/*",part));
            return all;
        }
        return String.valueOf(value);
    }

    /** An ingredient or a product. Each pair is a name and its mark. One mark for all goes into nbt, different ones into nbts, in the order of the items. */
    public static Map<String,Object> part(List<String[]> any,int count) {
        List<String> items = new ArrayList<>(), marks = new ArrayList<>();
        Set<String> seen = new HashSet<>();
        for (String[] one : any) if (seen.add(one[0]+one[1])) { items.add(one[0]); marks.add(one[1]); }
        Map<String,Object> part = new LinkedHashMap<>();
        part.put("items",items);
        part.put("count",count);
        Set<String> kinds = new HashSet<>(marks);
        if (kinds.size()>1) part.put("nbts",marks);
        else if (!kinds.isEmpty() && !kinds.equals(Collections.singleton(""))) part.put("nbt",marks.get(0));
        return part;
    }

    /** Keeps is what is left in the grid after a craft, uses how many crafts a new tool lasts. Empty or 0 means unknown or nothing. */
    public static Map<String,Object> about(String name,List<String> ore,String material,int max,String keeps,long uses) {
        Map<String,Object> row = new LinkedHashMap<>();
        row.put("name",name);
        if (!ore.isEmpty()) row.put("ore",ore);
        if (!material.isEmpty()) row.put("material",material);
        if (max!=STACK) row.put("max",max);
        if (!keeps.isEmpty()) row.put("keeps",keeps);
        if (uses>0) row.put("uses",uses);
        return row;
    }
}
