package dev.autoplayer;

final class Odds {
    private Odds() {}

    /** The most of a product that this many runs give in all but one of 100,000 tries. lineplan.py counts the same way. */
    static int least(int runs,double chance) {
        double term = Math.pow(1-chance,runs), total = 0;
        for (int k=0;k<runs;k++) {
            total += term;
            if (total>=1e-5) return k;
            term *= (double) (runs-k)/(k+1)*chance/(1-chance);
        }
        return runs;
    }
}
