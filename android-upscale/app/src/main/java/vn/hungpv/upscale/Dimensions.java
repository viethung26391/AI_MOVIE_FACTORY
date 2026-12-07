package vn.hungpv.upscale;
final class Dimensions {
    static int[] oriented(int w,int h,int rotation) {
        if(w<=0||h<=0) throw new IllegalArgumentException("Invalid dimensions");
        return Math.floorMod(rotation,180)==90?new int[]{h,w}:new int[]{w,h};
    }
    static int[] target(int w,int h,int s) {
        if(w<=0||h<=0||(s!=1080&&s!=1440&&s!=2160))throw new IllegalArgumentException("Invalid size");
        return w>=h?new int[]{even(w*(double)s/h),s}:new int[]{s,even(h*(double)s/w)};
    }
    private static int even(double v){return Math.max(2,(int)(Math.round(v/2)*2));}
}