package dev.autoplayer.core;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/**
 * A small world with a player that follows the movement rules of Minecraft 1.7.10 as far as they matter here:
 * gravity, jumps, friction, ladders, water, sneaking at edges, reach and line of sight.
 * Counts everything that would hurt or that a player could not do.
 */
final class Sim implements World, Body {
    static final int W = 160, H = 80;
    final char[] cells = new char[W*H*W];
    final byte[] walls = new byte[W*H*W];
    double x, y, z, vx, vy, vz, lx, ly = -1, lz, fallen;
    boolean ground, bumped, forward, jump, sneak, hammer;
    int air = 300, view = 1000, blocks, ladders, ticks, dug, placed;
    int lastPlaced = -9;
    /** How much longer a grave takes. */
    int tough = 1;
    /** Everything that must never happen. */
    int trampled, hurt, floods, buried, cheats, machines;
    String why = "";
    private int[] target;
    private double progress;
    private boolean digging;
    final Map<String,Integer> bag = new HashMap<>();
    int rest = 30;

    Sim(int floor) {
        for (int a=0;a<W;a++) for (int b=0;b<W;b++) for (int c=0;c<H;c++) cells[at(a,c,b)] = c==0 ? 'b' : c<floor ? '#' : '.';
    }
    static int at(int x,int y,int z) { return (y*W+z)*W+x; }
    char get(int x,int y,int z) { return x<0 || z<0 || x>=W || z>=W || y<0 ? 'b' : y>=H ? '.' : cells[at(x,y,z)]; }
    void set(int x,int y,int z,char c) { cells[at(x,y,z)] = c; }
    void box(int x,int y,int z,int x2,int y2,int z2,char c) { for (int a=x;a<=x2;a++) for (int b=y;b<=y2;b++) for (int d=z;d<=z2;d++) set(a,b,d,c); }
    void rung(int x,int y,int z,int wall) { set(x,y,z,'H'); walls[at(x,y,z)] = (byte) wall; }
    Sim stand(int a,int b,int c) { x = a+.5; y = b; z = c+.5; ground = true; vx = vy = vz = fallen = 0; return this; }
    int[] feet() { return new int[]{(int) Math.floor(x),(int) Math.floor(y+.2),(int) Math.floor(z)}; }

    // World
    public boolean loaded(int a,int b,int c) { return Math.abs(a-x)<=view && Math.abs(c-z)<=view; }
    public boolean solid(int a,int b,int c) { return ".wlHFyerERuU".indexOf(get(a,b,c))<0; }
    public double height(int a,int b,int c) { char k = get(a,b,c); return !solid(a,b,c) ? 0 : k=='s' ? .5 : k=='f' ? 1.5 : 1; }
    public boolean liquid(int a,int b,int c) { char k = get(a,b,c); return k=='w' || k=='l'; }
    public boolean climbable(int a,int b,int c) { return get(a,b,c)=='H'; }
    public int wall(int a,int b,int c) { return climbable(a,b,c) ? walls[at(a,b,c)] : -1; }
    public boolean hazard(int a,int b,int c) { char k = get(a,b,c); return k=='l' || k=='F'; }
    public boolean breakable(int a,int b,int c) { return "#ogtLdc".indexOf(get(a,b,c))>=0; }
    public boolean plant(int a,int b,int c) { return "tLy".indexOf(get(a,b,c))>=0; }
    public boolean falls(int a,int b,int c) { return get(a,b,c)=='g'; }
    public double effort(int a,int b,int c) { char k = get(a,b,c); return k=='g' ? 4 : k=='r' ? 1 : k=='L' ? 2 : 8; }
    public String name(int a,int b,int c) { char k = get(a,b,c); return k=='t' ? "minecraft:log:0" : k=='y' ? "minecraft:sapling:0" : k=='h' ? "minecraft:hopper:0" : "sim:"+k+":0"; }
    public boolean log(int a,int b,int c) { return get(a,b,c)=='t'; }
    public boolean sapling(int a,int b,int c) { return get(a,b,c)=='y'; }
    public boolean soil(int a,int b,int c) { return get(a,b,c)=='d'; }
    public boolean sky(int a,int b,int c) { for (int up=b;up<H;up++) if (solid(a,up,c)) return false; return true; }
    public boolean machine(int a,int b,int c) { return "Mh".indexOf(get(a,b,c))>=0; }
    public int sticks(int a,int b,int c) { char k = get(a,b,c); return k=='u' ? 1 : k=='U' ? 2 : 0; }
    public boolean grave(int a,int b,int c) { return get(a,b,c)=='G'; }
    public int crop(int a,int b,int c) { char k = get(a,b,c); return k=='r' || k=='R' ? 2 : "eEuU".indexOf(k)>=0 ? 1 : 0; }
    public String seed(int a,int b,int c) { return get(a,b,c)=='r' ? "minecraft:wheat_seeds:0" : null; }
    public int layers() { return H; }
    public Kind kind(String id) {
        final char want = id.contains("ore") ? 'o' : id.contains("log") ? 't' : id.contains("gravel") ? 'g' : id.contains("brick") ? 'B' : id.contains("clay") ? 'c' : 0;
        Go.check(want!=0,"Unknown block ID");
        return new Kind() {
            public boolean at(int a,int b,int c) { return get(a,b,c)==want; }
            public boolean ore() { return want=='o'; }
        };
    }

    // Body
    public double x() { return x; }
    public double y() { return y; }
    public double z() { return z; }
    public boolean ground() { return ground; }
    public boolean wet() { return get((int) Math.floor(x),(int) Math.floor(y+.4),(int) Math.floor(z))=='w'; }
    public boolean climbing() { return get((int) Math.floor(x),(int) Math.floor(y),(int) Math.floor(z))=='H'; }
    public int air() { return air; }
    public void look(double a,double b,double c) { lx = a-x; ly = b-y-1.62; lz = c-z; }
    public void keys(boolean f,boolean j,boolean s) { forward = f; jump = j; sneak = s; }
    public void rest() { digging = false; target = null; progress = 0; chewed = idle = 0; pressed = false; }
    /** The use button is down. With nothing left to chew it would click on the next block. */
    private boolean pressed;
    private int idle;
    /** Hunger, what each food is worth, what was eaten, and which way each hopper leads. */
    int hunger = 20, chewed, axe;
    String hand = "";
    final Map<String,int[]> meals = new java.util.TreeMap<>();
    final List<String> eaten = new ArrayList<>();
    final Map<String,Integer> leads = new HashMap<>();
    public int hunger() { return hunger; }
    public List<Meal.Food> foods() {
        List<Meal.Food> all = new ArrayList<>();
        for (Map.Entry<String,int[]> e : meals.entrySet()) if (held(e.getKey())>0) {
            int n = java.util.Collections.frequency(eaten,e.getKey());
            all.add(new Meal.Food(e.getKey(),n<4 ? e.getValue()[0] : e.getValue()[0]/2,e.getValue()[0],n));
        }
        return all;
    }
    public boolean hold(String item) { if (held(item)<1) return false; if (!hand.equals(item)) chewed = 0; hand = item; return true; }
    public boolean eat(String item) {
        if (!hold(item) || !meals.containsKey(item) || hunger>=20) { cheats++; why = "cannot eat "+item; return false; }
        pressed = true;
        if (++chewed<32) return true;
        for (Meal.Food f : foods()) if (f.id.equals(item)) hunger = Math.min(20,hunger+f.now);
        chewed = 0;
        eaten.add(item);
        bag.merge(item,-1,Integer::sum);
        return true;
    }
    public boolean apply(int a,int b,int c,String item) {
        if (!sees(a,b,c)) return false;
        if (sneak || get(a,b,c)!='u' || !item.contains("sapling") || !hold(item)) { cheats++; why = "wrong click on "+get(a,b,c); return false; }
        bag.merge(item,-1,Integer::sum);
        set(a,b,c,'U');
        return true;
    }
    public int blocks() { return blocks; }
    public int ladders() { return ladders; }
    public boolean wide() { return hammer; }
    public boolean harvests(int a,int b,int c) { return true; }
    public int free() { return rest; }
    public Map<String,Integer> bag() { return new HashMap<>(bag); }
    public int[] drop() { return null; }

    /** The first block that the eye meets on the way to this point, or null. */
    private int[] sight(double a,double b,double c) {
        double ex = x, ey = y+1.62, ez = z;
        int n = (int) (Math.sqrt((a-ex)*(a-ex)+(b-ey)*(b-ey)+(c-ez)*(c-ez))*40)+1;
        for (int i=0;i<=n;i++) {
            double t = i/(double) n;
            int px = (int) Math.floor(ex+(a-ex)*t), py = (int) Math.floor(ey+(b-ey)*t), pz = (int) Math.floor(ez+(c-ez)*t);
            if (solid(px,py,pz) || soft!=null && px==soft[0] && py==soft[1] && pz==soft[2]) return new int[]{px,py,pz};
        }
        return null;
    }
    /** A plant that is looked at. It hides nothing else. */
    private int[] soft;
    private boolean sees(int a,int b,int c) {
        soft = new int[]{a,b,c};
        try { return clear(a,b,c); } finally { soft = null; }
    }
    private boolean clear(int a,int b,int c) {
        double gap = Math.sqrt(Math.pow(a+.5-x,2)+Math.pow(b+.5-y-1.62,2)+Math.pow(c+.5-z,2));
        if (gap>4.6) return false;
        double[][] spots = {{.5,.5,.5},{.02,.5,.5},{.98,.5,.5},{.5,.02,.5},{.5,.98,.5},{.5,.5,.02},{.5,.5,.98}};
        for (double[] s : spots) {
            int[] hit = sight(a+s[0],b+s[1],c+s[2]);
            if (hit!=null && hit[0]==a && hit[1]==b && hit[2]==c) return true;
        }
        return false;
    }
    public boolean dig(int a,int b,int c,boolean wide) {
        if (!solid(a,b,c) && crop(a,b,c)==0 && !sapling(a,b,c) || !sees(a,b,c)) return false;
        look(a+.5,b+.5,c+.5);
        if (target==null || target[0]!=a || target[1]!=b || target[2]!=c) { target = new int[]{a,b,c}; progress = 0; }
        digging = true;
        // Under water or afloat it goes five times slower.
        double slow = (get((int) Math.floor(x),(int) Math.floor(y+1.62),(int) Math.floor(z))=='w' ? 5 : 1)*(ground || climbing() ? 1 : 5);
        if (++progress<effort(a,b,c)*("cG".indexOf(get(a,b,c))>=0 ? slow : 1)*(get(a,b,c)=='G' ? tough : 1)) return true;
        rest();
        int[] n = {0,0,0};
        if (wide && hammer) {
            double u = Math.abs(lx), v = Math.abs(ly), w = Math.abs(lz);
            if (u>=v && u>=w) n = new int[]{0,1,1}; else if (w>=v) n = new int[]{1,1,0}; else n = new int[]{1,0,1};
        }
        for (int i=-n[0];i<=n[0];i++) for (int j=-n[1];j<=n[1];j++) for (int k=-n[2];k<=n[2];k++) smash(a+i,b+j,c+k,i==0 && j==0 && k==0);
        return true;
    }
    private void smash(int a,int b,int c,boolean aimed) {
        char was = get(a,b,c);
        if (was=='G') { set(a,b,c,'w'); bag.merge("lost",5,Integer::sum); return; }
        if (was=='r') { set(a,b,c,'.'); bag.merge("wheat",1,Integer::sum); bag.merge("minecraft:wheat_seeds:0",1,Integer::sum); return; }
        if ("eERy".indexOf(was)>=0) { cheats++; why = "dug a plant that has to stay"; return; }
        if (was=='c') {
            for (int[] d : new int[][]{{1,0,0},{-1,0,0},{0,1,0},{0,-1,0},{0,0,1},{0,0,-1}}) if (get(a+d[0],b+d[1],c+d[2])=='l') { floods++; why = "lava beside clay"; }
            set(a,b,c,get(a,b+1,c)=='w' ? 'w' : '.');
            bag.merge("clay",1,Integer::sum);
            dug++;
            return;
        }
        if (!breakable(a,b,c)) { if (aimed && solid(a,b,c)) { machines++; why = "dug "+get(a,b,c); } return; }
        for (int[] d : new int[][]{{1,0,0},{-1,0,0},{0,1,0},{0,0,1},{0,0,-1}}) if (liquid(a+d[0],b+d[1],c+d[2])) { floods++; why = "flood at "+a+"/"+b+"/"+c; }
        if (get(a,b-1,c)=='l') { floods++; why = "lava below"; }
        String name = get(a,b,c)=='o' ? "ore" : get(a,b,c)=='g' ? "gravel" : get(a,b,c)=='t' ? "log" : get(a,b,c)=='L' ? "leaves" : get(a,b,c)=='d' ? "minecraft:dirt:0" : "stone";
        bag.merge(name,1,Integer::sum);
        if (name.equals("stone")) blocks++;
        dug++;
        set(a,b,c,'.');
        for (int up=b+1;get(a,up,c)=='g';up++) {
            int down = up;
            while (get(a,down-1,c)=='.') down--;
            set(a,up,c,'.');
            set(a,down,c,'g');
        }
    }
    public int held(String item) { return item.isEmpty() ? blocks : bag.getOrDefault(item,0); }
    public String sapling() { return held("minecraft:sapling:0")>0 ? "minecraft:sapling:0" : null; }
    public boolean use(int a,int b,int c) {
        if (get(a,b,c)=='.' || !sees(a,b,c)) return false;
        if (machine(a,b,c)) { machines++; why = "opened a machine"; }
        if (get(a,b,c)=='R') { set(a,b,c,'E'); bag.merge("crop",1,Integer::sum); }
        return true;
    }
    public boolean place(int a,int b,int c,int side) { return lay(a,b,c,side,""); }
    public boolean lay(int a,int b,int c,int side,String item) {
        int na = a+(side<4 ? DX[side] : 0), nb = side==4 ? b-1 : b, nc = c+(side<4 ? DZ[side] : 0);
        if (machine(na,nb,nc) && !sneak) { machines++; why = "clicked a machine"; }
        if (held(item)<1 || solid(a,b,c) || !solid(na,nb,nc) || touches(a,b,c,1,1)) return false;
        // The clicked face has to look at the eye.
        double fx = a+.5+(na-a)*.5, fy = b+.5+(nb-b)*.5, fz = c+.5+(nc-c)*.5;
        boolean seen = (x-fx)*(a-na)+(y+1.62-fy)*(b-nb)+(z-fz)*(c-nc)>.01 && Math.sqrt(Math.pow(fx-x,2)+Math.pow(fy-y-1.62,2)+Math.pow(fz-z,2))<4.6;
        if (!seen) { cheats++; return false; }
        // Four ticks between two clicks, like a held button.
        if (ticks-lastPlaced<4) { cheats++; why = "placed too fast"; }
        lastPlaced = ticks;
        char what = item.isEmpty() ? '#' : item.contains("cropSticks") ? 'u' : item.contains("hopper") ? 'h' : item.contains("chest") || item.contains("blockmachines") ? 'M' : item.contains("dirt") ? 'd' : item.contains("sapling") ? 'y' : item.contains("seeds") ? 'e' : 'B';
        if (what=='u' && (sneak || get(a,b,c)!='.' || side!=4 || !soil(a,b-1,c))) { cheats++; why = "crossed sticks"; return false; }
        if (what=='h') leads.put(a+"/"+b+"/"+c,side);
        if (what=='y' && (side!=4 || !soil(a,b-1,c)) || what=='e' && (side!=4 || get(a,b-1,c)!='a')) return false;
        if (item.isEmpty()) blocks--; else bag.merge(item,-1,Integer::sum);
        placed++;
        set(a,b,c,what);
        return true;
    }
    public boolean ladder(int a,int b,int c,int wall) {
        if (ladders<1 || get(a,b,c)!='.' || !solid(a+DX[wall],b,c+DZ[wall])) return false;
        ladders--;
        rung(a,b,c,wall);
        return true;
    }

    // Movement
    private boolean touches(int a,int b,int c,double top,double width) {
        return x+.3>a && x-.3<a+width && z+.3>c && z-.3<c+width && y+1.8>b && y<b+top;
    }
    private boolean hits(double a,double b,double c) {
        for (int i=(int) Math.floor(a-.2999);i<=(int) Math.floor(a+.2999);i++) for (int k=(int) Math.floor(c-.2999);k<=(int) Math.floor(c+.2999);k++)
            for (int j=(int) Math.floor(b)-1;j<=(int) Math.floor(b+1.7999);j++) {
                double top = height(i,j,k);
                if (top>0 && b+1.7999>j && b<j+top-1e-7) return true;
            }
        return false;
    }
    private double slide(double from,double by,int axis) {
        double done = 0, step = Math.signum(by)*.01;
        while (Math.abs(done)<Math.abs(by)) {
            double next = Math.abs(by-done)<.01 ? by : done+step;
            if (hits(axis==0 ? from+next : x,axis==1 ? from+next : y,axis==2 ? from+next : z)) {
                if (axis==1 && by<0) { double top = Math.round((from+next+.005)*2)/2.0; if (Math.abs(top-from-next)<.02) return top-from; }
                return done;
            }
            done = next;
        }
        return by;
    }
    /** One tick. */
    void step() {
        ticks++;
        if (pressed && chewed==0 && ++idle>1) { cheats++; why = "use button still down"; }
        if (hand.equals(Meal.AXE) && held(hand)>0 && ++axe%40==0 && hunger<20) hunger++;
        boolean wet = wet(), rungs = climbing();
        double push = forward ? .98*(sneak ? .3 : 1) : 0, flat = Math.hypot(lx,lz);
        double ux = flat<1e-4 ? 0 : lx/flat, uz = flat<1e-4 ? 0 : lz/flat;
        if (jump) { if (wet) vy += .04; else if (ground) vy = .42; }
        double speed = wet ? .02 : ground ? .1 : .02;
        vx += ux*push*speed;
        vz += uz*push*speed;
        if (rungs) {
            vx = Math.max(-.15,Math.min(.15,vx));
            vz = Math.max(-.15,Math.min(.15,vz));
            fallen = 0;
            vy = Math.max(vy,-.15);
            if (sneak && vy<0) vy = 0;
        }
        double mx = vx, mz = vz;
        if (sneak && ground) {
            while (mx!=0 && !hits(x+mx,y-1,z)) mx = Math.abs(mx)<.05 ? 0 : mx-Math.signum(mx)*.05;
            while (mz!=0 && !hits(x+mx,y-1,z+mz)) mz = Math.abs(mz)<.05 ? 0 : mz-Math.signum(mz)*.05;
        }
        boolean was = ground;
        double my = slide(y,vy,1);
        ground = vy<0 && my!=vy;
        if (vy!=my) vy = 0;
        y += my;
        double ax = slide(x,mx,0);
        x += ax;
        double az = slide(z,mz,2);
        z += az;
        bumped = ax!=mx || az!=mz;
        if (bumped && (was || ground)) {  // Up a slab without a jump.
            double ox = x, oy = y, oz = z;
            x -= ax; z -= az;
            y += slide(y,.5,1);
            double bx = slide(x,mx,0); x += bx;
            double bz = slide(z,mz,2); z += bz;
            if (bx*bx+bz*bz>ax*ax+az*az+1e-9) { y += slide(y,-.5,1); ground = true; } else { x = ox; y = oy; z = oz; }
        }
        if (bumped) { if (ax!=mx) vx = 0; if (az!=mz) vz = 0; }
        if (my<0) fallen -= my;
        if (wet() || climbing()) fallen = 0;
        if (ground) { if (fallen>3.6) { hurt++; why = "fell "+fallen; } fallen = 0; }
        if (rungs && bumped) vy = .2;
        if (wet) {
            vx *= .8; vz *= .8; vy = vy*.8-.02;
            if (bumped && !hits(x+vx,y+vy+.6,z+vz)) vy = .3;
        } else {
            vy = (vy-.08)*.98;
            double rub = was ? .546 : .91;
            vx *= rub; vz *= rub;
        }
        if (crop((int) Math.floor(x),(int) Math.floor(y+.1),(int) Math.floor(z))>0) { trampled++; why = "in the crops"; }
        int hx = (int) Math.floor(x), hy = (int) Math.floor(y+1.62), hz = (int) Math.floor(z);
        if (get(hx,hy,hz)=='w') { if (--air<0) { hurt++; why = "drowned"; } } else air = 300;
        if (solid(hx,hy,hz)) { buried++; why = "head in "+get(hx,hy,hz); }
        for (int i=(int) Math.floor(x-.3);i<=(int) Math.floor(x+.3);i++) for (int k=(int) Math.floor(z-.3);k<=(int) Math.floor(z+.3);k++)
            for (int j=(int) Math.floor(y);j<=(int) Math.floor(y+1.8);j++) if (hazard(i,j,k)) { hurt++; why = "burned"; }
    }
    boolean fine() { return hurt+floods+buried+cheats+machines+trampled==0; }
    String trouble() { return "hurt "+hurt+", floods "+floods+", buried "+buried+", cheats "+cheats+", machines "+machines+", trampled "+trampled+" ("+why+")"; }
}
