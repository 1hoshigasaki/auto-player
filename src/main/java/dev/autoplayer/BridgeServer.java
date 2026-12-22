package dev.autoplayer;

import com.google.gson.Gson;
import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.io.InputStream;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.Executors;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.atomic.AtomicReference;

/** HTTP workers exchange immutable snapshots and requests with the Minecraft thread. */
final class BridgeServer implements AutoCloseable {
    record Pending(Command command, long expires) {}
    private static final Gson JSON = new Gson();
    private static final Map<String,String> FILES = Map.of(
            "/","index.html", "/app.js","app.js", "/style.css","style.css", "/icon.svg","icon.svg");
    private final AtomicReference<Pending> inbox = new AtomicReference<>();
    private final String token = UUID.randomUUID().toString();
    private final HttpServer server;
    private final ExecutorService workers = Executors.newFixedThreadPool(3, task -> {
        Thread t = new Thread(task,"auto-player-http");
        t.setDaemon(true);
        return t;
    });
    private volatile String snapshot = "{\"status\":\"starting\"}";
    volatile byte[] catalog;
    private final String host;

    BridgeServer(int port) throws IOException {
        server = HttpServer.create(new InetSocketAddress("127.0.0.1",port), 12);
        host = "127.0.0.1:" + server.getAddress().getPort();
        server.createContext("/", this::serve);
        server.setExecutor(workers);
        server.start();
    }
    String url() { return "http://" + host; }
    void publish(Object state) { snapshot = JSON.toJson(state); }
    Command poll() {
        Pending next = inbox.getAndSet(null);
        return next == null || System.nanoTime() > next.expires ? null : next.command;
    }
    void discard() { inbox.set(null); }

    private void serve(HttpExchange ex) throws IOException {
        try (ex) {
            var req = ex.getRequestHeaders();
            var headers = ex.getResponseHeaders();
            headers.set("Cache-Control","no-store");
            headers.set("X-Content-Type-Options","nosniff");
            headers.set("Content-Security-Policy",
                    "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'");
            String origin = req.getFirst("Origin");
            if (!host.equals(req.getFirst("Host")) || (origin != null && !url().equals(origin))) {
                error(ex,403,"Use "+url()); return;
            }
            String path = ex.getRequestURI().getRawPath();
            if (ex.getRequestMethod().equals("GET")) {
                if (path.equals("/api/state")) {
                    headers.set("X-Auto-Player", token);
                    send(ex,200,"application/json",snapshot);
                } else if (path.equals("/api/recipes")) {
                    byte[] bytes = catalog;
                    if (bytes == null) { error(ex,503,"Waiting for a private world and recipe scan"); return; }
                    headers.set("Content-Type","application/json");
                    headers.set("Content-Encoding","gzip");
                    ex.sendResponseHeaders(200, bytes.length);
                    ex.getResponseBody().write(bytes);
                } else if (FILES.containsKey(path)) {
                    try (InputStream in = BridgeServer.class.getResourceAsStream("/web/"+FILES.get(path))) {
                        if (in == null) { error(ex,500,"Dashboard asset missing"); return; }
                        String mime = path.equals("/") ? "text/html" :
                                path.endsWith("css") ? "text/css" : path.endsWith("svg") ? "image/svg+xml" : "text/javascript";
                        send(ex,200,mime,new String(in.readAllBytes(),StandardCharsets.UTF_8));
                    }
                } else error(ex,404,"Unknown endpoint");
                return;
            }
            if (!ex.getRequestMethod().equals("POST") || !path.equals("/api/command")) {
                error(ex,405,"Unsupported request"); return;
            }
            if (!token.equals(req.getFirst("X-Auto-Player")) ||
                    !"application/json".equalsIgnoreCase(req.getFirst("Content-Type"))) {
                error(ex,403,"Read state first and send a JSON command"); return;
            }
            byte[] bytes = ex.getRequestBody().readNBytes(1025);
            if (bytes.length>1024) { error(ex,413,"Request too large"); return; }
            Command cmd;
            try { cmd = Command.parse(new String(bytes,StandardCharsets.UTF_8)); }
            catch (IllegalArgumentException bad) { error(ex,400,bad.getMessage()); return; }
            catch (RuntimeException bad) { error(ex,400,"Invalid command"); return; }
            long now = System.nanoTime();
            Pending request = new Pending(cmd,now+2_000_000_000L);
            if (cmd.action().equals("stop")) {
                // Stop preempts an outstanding command, even while the game is paused.
                inbox.set(new Pending(cmd,Long.MAX_VALUE));
            } else {
                Pending prior = inbox.get();
                if ((prior != null && prior.expires >= now) || !inbox.compareAndSet(prior,request)) {
                    error(ex,409,"Another command is pending"); return;
                }
            }
            send(ex,202,"application/json","{\"queued\":true}");
        }
    }
    private static void error(HttpExchange ex,int code,String error) throws IOException {
        send(ex,code,"application/json",JSON.toJson(Map.of("error",error)));
    }
    private static void send(HttpExchange ex,int code,String mime,String body) throws IOException {
        ex.getResponseHeaders().set("Content-Type",mime+"; charset=utf-8");
        byte[] bytes = body.getBytes(StandardCharsets.UTF_8);
        ex.sendResponseHeaders(code,bytes.length);
        ex.getResponseBody().write(bytes);
    }
    public void close() { server.stop(0); workers.shutdownNow(); }
}
