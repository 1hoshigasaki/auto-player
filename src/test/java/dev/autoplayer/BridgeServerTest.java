package dev.autoplayer;

import org.junit.Test;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.util.List;
import java.util.Map;
import static org.junit.Assert.*;

public class BridgeServerTest {
    private final HttpClient http = HttpClient.newHttpClient();
    private static final String WALK = "{\"action\":\"walk\",\"session\":\"abc\",\"x\":15,\"y\":64,\"z\":-5}";
    /** The same numbers as in test_lineplan.py. */
    @Test public void aLotPromisesWhatAlwaysComes() {
        assertEquals(7,Odds.least(64,.35));
        assertEquals(3,Odds.least(64,.25));
        assertEquals(13,Odds.least(64,.45));
        assertEquals(0,Odds.least(64,.1));
        assertEquals(8,Odds.least(8,1));
    }
    private static final String STOP = "{\"action\":\"stop\"}";
    private static final String MINE = "{\"action\":\"mine\",\"session\":\"abc\",\"block\":\"gtceu:tin_ore\",\"count\":2}";

    private HttpResponse<String> call(String url, String token, String body, String origin) throws Exception {
        var req = HttpRequest.newBuilder(URI.create(url));
        if (origin != null) req.header("Origin",origin);
        if (token != null) req.header("X-Auto-Player",token);
        if (body != null) req.header("Content-Type","application/json").POST(HttpRequest.BodyPublishers.ofString(body));
        return http.send(req.build(),HttpResponse.BodyHandlers.ofString());
    }
    @Test public void dashboardAndLocalOrigin() throws Exception {
        try (var bridge = new BridgeServer(0)) {
            var base = bridge.url();
            for (String file : new String[]{"/","/app.js","/style.css","/icon.svg"}) {
                var asset = call(base+file,null,null,null);
                assertEquals(200,asset.statusCode());
                assertFalse(asset.body().isBlank());
            }
            bridge.publish(Map.of("status","waiting"));
            var state = call(base+"/api/state",null,null,null);
            assertEquals("{\"status\":\"waiting\"}",state.body());
            assertEquals(403,call(base+"/api/state",null,null,"https://example.org").statusCode());
            String token = state.headers().firstValue("X-Auto-Player").orElseThrow();
            String url = base+"/api/command";
            assertEquals(403,call(url,null,WALK,base).statusCode());
            assertEquals(403,call(url,token,MINE,"https://example.org").statusCode());
            assertEquals(413,call(url,token,"a".repeat(1025),base).statusCode());
            assertEquals(400,call(url,token,"{}",base).statusCode());
            assertNull(bridge.poll());
        }
    }
    @Test public void stopPreemptsCommands() throws Exception {
        try (var bridge = new BridgeServer(0)) {
            String base = bridge.url();
            String token = call(base+"/api/state",null,null,null).headers().firstValue("X-Auto-Player").orElseThrow();
            String url = base+"/api/command";
            assertEquals(202,call(url,token,MINE,base).statusCode());
            assertEquals(409,call(url,token,WALK,base).statusCode());
            assertEquals(202,call(url,token,STOP,base).statusCode());
            assertEquals(409,call(url,token,WALK,base).statusCode());
            assertEquals("stop",bridge.poll().action());
            assertNull(bridge.poll());
            assertEquals(202,call(url,token,WALK,base).statusCode());
            assertEquals(-5,bridge.poll().z());
            assertEquals(202,call(url,token,MINE,base).statusCode());
            bridge.discard();
            assertNull(bridge.poll());
        }
    }
    @Test public void networkCommands() {
        String at="{\"action\":\"ACT\",\"session\":\"a\",\"x\":1,\"y\":64,\"z\":-7,\"side\":\"up\"";
        for (var op : new String[]{"ae_place","ae_remove","ae_card","ae_cancel","ae_abort"})
            assertEquals("ae2:pattern_provider",Command.parse(at.replace("ACT",op)+",\"item\":\"ae2:pattern_provider\"}").block());
        assertEquals("ae2:priority/-10",Command.parse(at.replace("ACT","ae_setting")+",\"setting\":\"ae2:priority/-10\"}").block());
        assertThrows(IllegalArgumentException.class,() -> Command.parse(at.replace("ACT","ae_setting")+",\"setting\":\"say hello\"}"));
        assertThrows(IllegalArgumentException.class,() -> Command.parse(at.replace("ACT","ae_setting")+",\"item\":\"ae2:priority/1\"}"));
        assertEquals(32,Command.parse(at.replace("ACT","ae_pattern")+",\"recipe\":\"gtceu:bender/iron_plate\",\"count\":32}").count());
        assertEquals("gtceu:electrolyzer/a|gtceu:rutile_dust",Command.parse(at.replace("ACT","ae_pattern")+",\"recipe\":\"gtceu:electrolyzer/a\",\"count\":1,\"product\":\"gtceu:rutile_dust\"}").block());
        assertEquals("a:b|c:d|e:f",Command.parse(at.replace("ACT","ae_pattern")+",\"recipe\":\"a:b\",\"count\":1,\"product\":\"c:d|e:f\"}").block());
        assertThrows(IllegalArgumentException.class,() -> Command.parse(at.replace("ACT","ae_pattern")+",\"recipe\":\"a:b\",\"count\":1,\"product\":\"c:d|say hello\"}"));
        assertEquals("a:b|c:d",Command.parse(at.replace("ACT","ae_forget")+",\"recipe\":\"a:b\",\"product\":\"c:d\"}").block());
        assertThrows(IllegalArgumentException.class,() -> Command.parse(at.replace("ACT","ae_forget")+",\"recipe\":\"a:b\"}"));
        String bus=at.replace("ACT","ae_filter")+",\"item\":\"gtceu:oxygen\",\"count\":";
        assertTrue(Command.parse(bus+"64000}").sound());
        assertTrue(Command.parse(bus+"0}").sound());
        assertThrows(IllegalArgumentException.class,() -> Command.parse(bus+"1000001}"));
        String tunnel=at.replace("ACT","ae_tunnel")+",\"count\":";
        assertEquals(65535,Command.parse(tunnel+"65535}").count());
        assertEquals(0,Command.parse(tunnel+"0}").count());
        assertThrows(IllegalArgumentException.class,() -> Command.parse(tunnel+"65536}"));
        assertThrows(IllegalArgumentException.class,() -> Command.parse(at.replace("ACT","ae_nodes")+",\"count\":0}"));
        assertFalse(new Command("ae_store","a",0,0,0,"minecraft:coal",65,"up").sound());
        assertFalse(new Command("ae_request","a",0,0,0,"minecraft:coal",0,"up").sound());
    }
    @Test public void commandValidation() {
        for (var op : new String[]{"prospect","yard"}) {
            String cmd="{\"action\":\""+op+"\",\"session\":\"abc\"";
            assertEquals(op,Command.parse(cmd+"}").action());
            assertThrows(IllegalArgumentException.class,() -> Command.parse(cmd+",\"x\":500}"));
        }
        assertEquals("gtceu:tin_ore",Command.parse(MINE).block());
        for (String bad : new String[]{WALK.replace("64","1.5"),WALK.replace("15","\"15\""),
                WALK.replace("15","30000000"), MINE.replace("2}","0}"), MINE.replace("2}","65}"),
                MINE.replace("tin_ore","Stone"), MINE.replace("mine","chat"), STOP.replace("}",",\"x\":0}"),
                "null","[]","{}"}) {
            assertThrows(IllegalArgumentException.class,() -> Command.parse(bad));
        }
    }
    @Test public void buildingValidation() {
        String at = WALK.replace("}",",\"count\":16}"), side = WALK.replace("}",",\"side\":\"west\"}");
        for (var op : new String[]{"platform","gaps","circuit"}) assertEquals(16,Command.parse(at.replace("walk",op)).count());
        for (var op : new String[]{"connect","output_items","output_fluids"}) {
            assertEquals("west",Command.parse(side.replace("walk",op)).side());
            assertThrows(IllegalArgumentException.class,() -> Command.parse(at.replace("walk",op)));
        }
        for (String way : new String[]{"down","east"})  // Soil for trees, and a bridge.
            assertEquals(way,Command.parse(at.replace("walk","platform").replace("}",",\"side\":\""+way+"\"}")).side());
        String cell = WALK.replace("}",",\"side\":\"up\",\"item\":\"gtceu:universal_fluid_cell\"}");
        assertEquals(0,Command.parse(cell.replace("walk","fill")).count());
        for (String action : new String[]{"fill","drain"}) assertTrue(Command.parse(cell.replace("walk",action)).sound());
        assertFalse(new Command("insert","a",0,0,0,"minecraft:coal",0,"up").sound());
        assertFalse(new Command("fill","a",0,0,0,"minecraft:water_bucket",65,"up").sound());
        assertEquals(1,Command.parse(cell.replace("walk","drain").replace("\"side\"","\"slot\":0,\"side\"")).count());
        assertEquals(36,Command.parse("{\"action\":\"purge\",\"session\":\"a\",\"item\":\"gtceu:bronze_drum\",\"slot\":35}").count());
        assertThrows(IllegalArgumentException.class,() -> Command.parse("{\"action\":\"purge\",\"session\":\"a\",\"item\":\"gtceu:bronze_drum\",\"slot\":36}"));
        assertEquals(63,Command.parse("{\"action\":\"climb\",\"session\":\"a\",\"y\":63}").y());
        assertEquals(9,Command.parse("{\"action\":\"plot\",\"session\":\"a\",\"count\":9}").count());
        assertEquals(0,Command.parse(at.replace("walk","circuit").replace("16","0")).count());
        for (String bad : new String[]{at.replace("walk","platform").replace("16","0"),at.replace("walk","circuit").replace("16","33"),
                at.replace("walk","trash")})
            assertThrows(IllegalArgumentException.class,() -> Command.parse(bad));
    }
    @Test public void floorStaysAboveGroundAndWater() {
        var tops=new int[7][7];
        var wet=new boolean[7][7];
        for (var row : tops) java.util.Arrays.fill(row,64);
        assertEquals(new Terrain.Levelling(65,25,0,25),Terrain.level(tops,wet,1,1,5));
        tops[2][2]=66;
        assertNull("No way up",Terrain.level(tops,wet,1,1,5));
        tops[0][3]=66;
        assertEquals(67,Terrain.level(tops,wet,1,1,5).y());
        tops[2][2]=64;
        tops[0][3]=65;
        wet[2][2]=true;  // The surface is at 65, so the floor is at 66.
        assertEquals(66,Terrain.level(tops,wet,1,1,5).y());
        wet[0][3]=true;
        assertNull("Only water beside it",Terrain.level(tops,wet,1,1,5));
        wet[2][2]=false;
        tops[4][4]=50;
        assertNull("Too steep",Terrain.level(tops,wet,1,1,5));
        tops[4][4]=Terrain.NONE;
        assertNull("Somebody built here",Terrain.level(tops,wet,1,1,5));
    }
    @Test public void stopRequestWorksOnce() throws Exception {
        var folder=java.nio.file.Files.createTempDirectory("quit");
        var file=folder.resolve("stop.request");
        java.nio.file.Files.createFile(file);
        var quit=new Quit(folder);
        assertFalse("Leftover removed",java.nio.file.Files.exists(file));
        for (int i=0;i<40;i++) assertFalse(quit.requested());
        java.nio.file.Files.createFile(file);
        int seen=0;
        for (int i=0;i<60;i++) if (quit.requested()) seen++;
        assertEquals(1,seen);
        java.nio.file.Files.delete(folder);
    }
    @Test public void trashListIsNarrow() {
        for (String ok : new String[]{"minecraft:cobblestone","minecraft:gravel","gtceu:marble_cobblestone","gtceu:tiny_stone_dust"})
            assertTrue(ok,Plant.disposable(ok));
        for (String bad : new String[]{"minecraft:diamond","gtceu:raw_tin","gtceu:tin_dust","gtceu:lv_macerator","minecraft:oak_log",
                "gtceu:iron_mining_hammer","gtceu:firebricks","minecraft:chest"}) assertFalse(bad,Plant.disposable(bad));
    }
    @Test public void workshopValidation() {
        assertEquals("survey",Command.parse("{\"action\":\"survey\",\"session\":\"a\"}").action());
        assertEquals("bucket",Command.parse("{\"action\":\"bucket\",\"session\":\"a\"}").action());
        for (String action : new String[]{"lava","gate"})
            assertEquals(action,Command.parse("{\"action\":\""+action+"\",\"session\":\"a\"}").action());
        for (String action : new String[]{"cast","ignite"})
            assertEquals(-7,Command.parse("{\"action\":\""+action+"\",\"session\":\"a\",\"x\":1,\"y\":64,\"z\":-7}").z());
        assertEquals("claim",Command.parse("{\"action\":\"claim\",\"session\":\"a\"}").action());
        assertEquals(15,Command.parse(WALK.replace("walk","shaft")).x());
        assertEquals(15,Command.parse(WALK.replace("walk","dig")).x());
        assertEquals(-5,Command.parse("{\"action\":\"trek\",\"session\":\"a\",\"x\":-5,\"z\":7}").x());
        assertEquals("minecraft:clay",Command.parse("{\"action\":\"scoop\",\"session\":\"a\",\"block\":\"minecraft:clay\",\"count\":16}").block());
        String gaps = WALK.replace("walk","gaps").replace("}",",\"count\":20}");
        assertEquals("up",Command.parse(gaps).side());
        assertEquals("east",Command.parse(gaps.replace("}",",\"side\":\"east\"}")).side());
        assertEquals("north",Command.parse(WALK.replace("walk","shutter").replace("}",",\"side\":\"north\"}")).side());
        assertEquals(0,Command.parse(WALK.replace("walk","toggle").replace("}",",\"count\":0}")).count());
        assertEquals("down",Command.parse(WALK.replace("walk","uncover").replace("}",",\"side\":\"down\"}")).side());
        assertEquals("gtceu:lv_conveyor_module",Command.parse(WALK.replace("walk","cover").replace("}",",\"side\":\"down\",\"item\":\"gtceu:lv_conveyor_module\"}")).block());
        assertThrows(IllegalArgumentException.class,() -> Command.parse(WALK.replace("walk","cover").replace("}",",\"side\":\"down\"}")));
        assertEquals("grove",Command.parse(gaps.replace("gaps","grove")).action());
        assertEquals("maintain",Command.parse(WALK.replace("walk","maintain")).action());
        assertEquals("up",Command.parse(WALK.replace("walk","face").replace("}",",\"side\":\"up\"}")).side());
        assertEquals("dive",Command.parse(WALK.replace("walk","dive")).action());
        assertThrows(IllegalArgumentException.class,
                () -> Command.parse("{\"action\":\"claim\",\"session\":\"a\",\"item\":\"minecraft:dirt\"}"));
        assertEquals(20,Command.parse("{\"action\":\"discard\",\"session\":\"a\",\"item\":\"minecraft:dirt\",\"count\":20}").count());
        String scout = "{\"action\":\"scout\",\"session\":\"a\",\"x\":40,\"z\":-9}";
        assertEquals(-9,Command.parse(scout).z());
        assertThrows(IllegalArgumentException.class,() -> Command.parse(scout.replace("40","1.5")));
        assertThrows(IllegalArgumentException.class,() -> Command.parse(WALK.replace("walk","scout")));
        String craft = MINE.replace("mine","craft").replace("block","recipe").replace(",\"count\":2","");
        assertEquals("gtceu:tin_ore",Command.parse(craft).block());
        assertEquals(1,Command.parse(craft).count());
        assertEquals(40,Command.parse(craft.replace("}",",\"count\":40}")).count());
        assertEquals("return",Command.parse(WALK.replace("walk","return")).action());
        String fields = WALK.replace("walk","insert").replace("}",
                ",\"item\":\"minecraft:stone\",\"side\":\"north\",\"count\":3}");
        assertEquals("north",Command.parse(fields).side());
        assertEquals(3,Command.parse(fields.replace("insert","ae_request")).count());
        for (String bad : new String[]{fields.replace("north","arbitrary"),fields.replace("3}","0}"),
                fields.replace("minecraft:stone","/give"),fields.replace("insert","inspect"),craft.replace("recipe","item")})
            assertThrows(IllegalArgumentException.class,() -> Command.parse(bad));
    }
    @Test public void severalAutoPlayersShareOneServer() {
        assertEquals(List.of(),Host.names(""));
        assertEquals(List.of("AutoPlayer","AutoMiner"),Host.names("AutoPlayer,AutoMiner,AutoPlayer"));
        for (String bad : new String[]{"AutoPlayer,","a b c","Auto-Player","ab"})
            assertThrows(IllegalArgumentException.class,() -> Host.names(bad));
    }
}
