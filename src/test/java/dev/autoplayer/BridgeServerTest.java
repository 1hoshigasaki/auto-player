package dev.autoplayer;

import org.junit.Test;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.util.Map;
import static org.junit.Assert.*;

public class BridgeServerTest {
    private final HttpClient http = HttpClient.newHttpClient();
    private static final String WALK = "{\"action\":\"walk\",\"session\":\"abc\",\"x\":15,\"y\":64,\"z\":-5}";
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
    @Test public void commandValidation() {
        assertEquals("gtceu:tin_ore",Command.parse(MINE).block());
        for (String bad : new String[]{WALK.replace("64","1.5"),WALK.replace("15","\"15\""),
                WALK.replace("15","30000000"), MINE.replace("2}","0}"), MINE.replace("2}","65}"),
                MINE.replace("tin_ore","Stone"), MINE.replace("mine","chat"), STOP.replace("}",",\"x\":0}"),
                "null","[]","{}"}) {
            assertThrows(IllegalArgumentException.class,() -> Command.parse(bad));
        }
    }
}
