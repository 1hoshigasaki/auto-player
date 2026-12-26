package dev.autoplayer.core;

import java.util.ArrayList;
import java.util.Collection;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * One visit to the quest book: look what is finished, then take the rewards, then see what came. The server decides and answers a little later.
 * Quests that take items away are only handed in by name. A reward with a choice is only taken when the caller names the choice.
 */
public final class Claim {
    public static final class Choice {
        final int reward;
        final List<String> options;
        public Choice(int reward,List<String> options) { this.reward = reward; this.options = options; }
    }
    public static final class Quest {
        public final String id, name;
        /** Open means that it can be worked on now. */
        public boolean open, done, claimed;
        /** Handing it in uses up items or fluids. */
        public boolean eats;
        /** Numbers of tasks that are only a box to tick. */
        public final List<Integer> boxes = new ArrayList<>();
        public final List<Choice> choices = new ArrayList<>();
        /** Slots that the rewards may need. */
        public int slots;
        public Quest(String id,String name) { this.id = id; this.name = name; }
    }
    public interface Book {
        List<Quest> all();
        /** Null when there is no such quest. */
        Quest one(String id);
        void detect(Collection<String> quests);
        void tick(String quest,int task);
        void choose(String quest,int reward,int option);
        void claim(Collection<String> quests);
        Map<String,Integer> bag();
        int free();
    }
    static final int LOOK = 20, WAIT = 60, SETTLE = 6;
    private final Book book;
    private final String quest;
    private final int pick;
    private final boolean hand;
    private final List<String> asked = new ArrayList<>();
    private final Map<String,Object> row = new LinkedHashMap<>();
    private Map<String,Integer> before;
    private int ticks, stage;

    /** An empty quest means all of them. Pick is -1 when the caller named none. Hand means hand in and take nothing. */
    public Claim(Book book,String quest,int pick,boolean hand) {
        this.book = book;
        this.quest = quest;
        this.pick = pick;
        this.hand = hand;
        Go.check(!quest.isEmpty() || pick<0,"Name the quest for this choice");
    }
    /** Null while it waits for the server. Throws with a reason when it cannot be done. */
    public Map<String,Object> tick() {
        ticks++;
        if (stage==0) { look(); stage = 1; ticks = 0; return null; }
        if (stage==1) {
            if (hand) return handed();
            if (ticks<LOOK && !(asked.isEmpty() && !quest.isEmpty())) return null;
            asked.clear();
            take();
            stage = 2;
            ticks = 0;
            return null;
        }
        if (stage==2) {
            if (ticks<WAIT && claimed()<asked.size()) return null;
            stage = 3;
            ticks = 0;
        }
        if (!asked.isEmpty() && ticks<SETTLE) return null;
        row.put("claimed",claimed());
        row.put("gained",Gain.of(before,book.bag()));
        return row;
    }
    private int claimed() {
        int n = 0;
        for (String id : asked) { Quest q = book.one(id); if (q!=null && q.claimed) n++; }
        return n;
    }
    private Quest named() {
        Quest q = book.one(quest);
        Go.check(q!=null,"No quest "+quest);
        return q;
    }

    private void look() {
        if (quest.isEmpty()) {
            for (Quest q : book.all()) if (q.open && !q.done && !q.eats) asked.add(q.id);
        } else {
            Quest q = named();
            Go.check(q.open || q.done,"This quest is still locked");
            if (hand) {
                Go.check(!q.done,"This quest is finished already");
                before = book.bag();
                for (int box : q.boxes) book.tick(q.id,box);
                asked.add(q.id);
            } else if (!q.done) {
                Go.check(!q.eats,"This quest takes items away. Hand it in with submit first");
                asked.add(q.id);
            }
        }
        if (!asked.isEmpty()) book.detect(asked);
    }
    private Map<String,Object> handed() {
        Quest q = named();
        if (!q.done && ticks<WAIT || ticks<SETTLE) return null;
        row.put("quest",q.id);
        row.put("name",q.name);
        row.put("completed",q.done);
        row.put("handed",Gain.of(book.bag(),before));
        return row;
    }

    private void take() {
        List<Object> choices = new ArrayList<>(), picks = new ArrayList<>(), open = new ArrayList<>();
        int done = 0, waiting = 0, left = book.free();
        before = book.bag();
        if (!quest.isEmpty()) {
            Quest q = named();
            Go.check(q.done,"This quest is not finished");
            Go.check(!q.claimed,"This reward was taken already");
            Go.check(left-q.slots>=Gain.SPARE,"Need "+(q.slots+Gain.SPARE)+" free slots");
            if (q.choices.isEmpty()) Go.check(pick<0,"This reward has no choice");
            else {
                Go.check(q.choices.size()==1,"This quest has more than one choice. A person has to take it");
                Choice c = q.choices.get(0);
                Go.check(pick>=0 && pick<c.options.size(),"Name a pick: "+list(c));
                book.choose(q.id,c.reward,pick);
                row.put("picked",c.options.get(pick));
            }
            asked.add(q.id);
        }
        for (Quest q : quest.isEmpty() ? book.all() : Collections.<Quest>emptyList()) {
            if (!q.done) { if (q.open && open.size()<60) open.add(q.id); continue; }
            done++;
            if (q.claimed) continue;
            if (!q.choices.isEmpty()) {
                choices.add(q.name);
                if (picks.size()<40) picks.add(detail(q));
            } else if (left-q.slots<Gain.SPARE) waiting++;
            else { left -= q.slots; asked.add(q.id); }
        }
        if (!asked.isEmpty()) book.claim(asked);
        row.put("asked",asked.size());
        if (!quest.isEmpty()) return;
        row.put("waiting",waiting);
        row.put("choices",choices);
        row.put("picks",picks);
        row.put("completed",done);
        row.put("open",open);
    }
    private static String list(Choice c) {
        StringBuilder text = new StringBuilder();
        for (int i=0;i<c.options.size();i++) text.append(i>0 ? ", " : "").append(i).append(" = ").append(c.options.get(i));
        return text.toString();
    }
    private static Map<String,Object> detail(Quest q) {
        Map<String,Object> one = new LinkedHashMap<>();
        one.put("quest",q.id);
        one.put("name",q.name);
        one.put("options",q.choices.get(0).options);
        return one;
    }
}
