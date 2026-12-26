package io.github.richardyusan.taskmanager;

import android.app.Activity;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.pm.PackageInfo;
import android.content.res.Configuration;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Color;
import android.graphics.drawable.ColorDrawable;
import android.os.BatteryManager;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.Process;
import android.text.Editable;
import android.text.InputType;
import android.text.TextWatcher;
import android.util.Log;
import android.util.SparseArray;
import android.util.TypedValue;
import android.view.View;
import android.view.ViewGroup;
import android.view.inputmethod.InputMethodManager;
import android.widget.EditText;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import androidx.core.widget.NestedScrollView;
import androidx.swiperefreshlayout.widget.SwipeRefreshLayout;

import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.Callable;
import java.util.concurrent.FutureTask;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;

/** The window. Python (termuxgui/__init__.py) calls the public methods from its own threads; every view is touched only on the main thread. */
public class MainActivity extends Activity {
    private static final String TAG = "TaskManager";
    private static final Object GILIRAN = new Object();              // one Python main() at a time
    private static int hidup = 0;                                    // windows that exist, main thread only

    private final Handler utama = new Handler(Looper.getMainLooper());
    private final LinkedBlockingQueue<String> antre = new LinkedBlockingQueue<>();
    private final AtomicInteger nomor = new AtomicInteger(1);
    private final SparseArray<View> v = new SparseArray<>();         // main thread only
    private final SparseArray<Bitmap> peta = new SparseArray<>();    // main thread only
    private volatile boolean tahan = false;
    private int aksen = 0xFF2DD4BF, kartu = 0xFF131A24;
    private float kepadatan;

    private final BroadcastReceiver baterai = new BroadcastReceiver() {
        @Override
        public void onReceive(Context c, Intent i) {
            simpanBaterai(i);
        }
    };

    // ---------- life cycle ----------
    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(null);
        hidup++;
        kepadatan = getResources().getDisplayMetrics().density;
        new Thread(this::python, "python").start();
    }

    private void python() {
        Throwable galat = null;
        synchronized (GILIRAN) {
            try {
                if (!Python.isStarted()) Python.start(new AndroidPlatform(getApplicationContext()));
                PackageInfo p = getPackageManager().getPackageInfo(getPackageName(), 0);
                Python.getInstance().getModule("apk_main").callAttr("jalan", this, getFilesDir().getPath(),
                        getApplicationInfo().nativeLibraryDir, Build.SUPPORTED_ABIS[0], p.versionName + "-" + p.lastUpdateTime);
            } catch (Throwable e) {
                Log.e(TAG, "stopped", e);
                galat = e;
            }
        }
        Throwable g = galat;
        utama.post(() -> {
            if (g != null && !isDestroyed()) tampilGalat(g);
            else if (hidup == 0) Process.killProcess(Process.myPid());   // nothing stays in memory after closing
            else if (!isDestroyed()) finish();
        });
    }

    private void tampilGalat(Throwable e) {
        tahan = false;
        TextView t = new TextView(this);
        int p = dp(16);
        t.setPadding(p, p, p, p);
        t.setTextIsSelectable(true);
        t.setText("Task Manager could not start.\n\n" + Log.getStackTraceString(e));
        ScrollView s = new ScrollView(this);
        s.addView(t);
        setContentView(s);
    }

    @Override
    protected void onStart() {
        super.onStart();
        Intent i = registerReceiver(baterai, new IntentFilter(Intent.ACTION_BATTERY_CHANGED));
        if (i != null) simpanBaterai(i);
        kirim("start", null, null);
    }

    @Override
    protected void onStop() {
        super.onStop();
        unregisterReceiver(baterai);
        kirim("stop", null, null);
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        hidup--;
        kirim("destroy", "aid", 0);
    }

    @Override
    public void onConfigurationChanged(Configuration c) {
        super.onConfigurationChanged(c);
        kepadatan = getResources().getDisplayMetrics().density;
        kirim("config", null, null);
    }

    @Override
    @SuppressWarnings("deprecation")
    public void onBackPressed() {
        if (tahan) kirim("back", null, null);
        else super.onBackPressed();
    }

    /** Without root /sys is closed, so the battery comes from Android; only while the window is visible. */
    private void simpanBaterai(Intent i) {
        String[] nama = {"", "UNKNOWN", "CHARGING", "DISCHARGING", "NOT CHARGING", "FULL"};
        int s = i.getIntExtra(BatteryManager.EXTRA_STATUS, 1), maks = i.getIntExtra(BatteryManager.EXTRA_SCALE, 100);
        int arus = getSystemService(BatteryManager.class).getIntProperty(BatteryManager.BATTERY_PROPERTY_CURRENT_NOW);
        try {
            JSONObject d = new JSONObject();
            d.put("percentage", Math.round(100f * i.getIntExtra(BatteryManager.EXTRA_LEVEL, 0) / Math.max(1, maks)));
            d.put("status", s > 0 && s < nama.length ? nama[s] : "UNKNOWN");
            d.put("temperature", i.getIntExtra(BatteryManager.EXTRA_TEMPERATURE, 0) / 10.0);
            d.put("current", arus == Integer.MIN_VALUE ? 0 : arus);
            File f = new File(getFilesDir(), "battery.json"), baru = new File(getFilesDir(), "battery.json.new");
            try (FileOutputStream o = new FileOutputStream(baru)) {
                o.write(d.toString().getBytes(StandardCharsets.UTF_8));
            }
            if (!baru.renameTo(f)) Log.w(TAG, "battery.json was not replaced");
        } catch (IOException | JSONException e) {
            Log.w(TAG, "battery", e);
        }
    }

    // ---------- helpers ----------
    private void kirim(String jenis, String kunci, Object nilai) {
        kirim(jenis, kunci, nilai, null, null);
    }

    private void kirim(String jenis, String k1, Object n1, String k2, Object n2) {
        try {
            JSONObject d = new JSONObject();
            d.put("type", jenis);
            if (k1 != null) d.put(k1, n1);
            if (k2 != null) d.put(k2, n2);
            antre.add(d.toString());
        } catch (JSONException e) {
            throw new IllegalStateException(e);
        }
    }

    private int dp(float x) {
        return Math.round(x * kepadatan);
    }

    private interface Kerja<T extends View> {
        void pada(T v);
    }

    /** Runs on the main thread, in order; views that are gone are skipped. */
    @SuppressWarnings("unchecked")
    private <T extends View> void pada(int id, Kerja<T> k) {
        utama.post(() -> {
            View x = v.get(id);
            if (x != null) k.pada((T) x);
        });
    }

    private <T> T minta(Callable<T> c, T bawaan) {
        FutureTask<T> f = new FutureTask<>(c);
        utama.post(f);
        try {
            return f.get(5, TimeUnit.SECONDS);
        } catch (Exception e) {
            Log.w(TAG, "no answer from the window", e);
            return bawaan;
        }
    }

    // ---------- called by Python ----------
    public String tunggu() throws InterruptedException {
        return antre.take();
    }

    public byte[] baca(String aset) throws IOException {
        try (InputStream i = getAssets().open(aset)) {
            ByteArrayOutputStream o = new ByteArrayOutputStream();
            byte[] b = new byte[65536];
            for (int n; (n = i.read(b)) > 0; ) o.write(b, 0, n);
            return o.toByteArray();
        }
    }

    public String[] daftar(String folder) throws IOException {
        return getAssets().list(folder);
    }

    public void toast(String s, boolean lama) {
        utama.post(() -> Toast.makeText(this, s, lama ? Toast.LENGTH_LONG : Toast.LENGTH_SHORT).show());
    }

    public void tahanKembali(boolean ya) {
        tahan = ya;
    }

    @SuppressWarnings("deprecation")
    public void tema(int bar, int warnaKartu, int latar, int warnaAksen) {
        utama.post(() -> {
            aksen = warnaAksen;
            kartu = warnaKartu;
            getWindow().setStatusBarColor(bar);
            getWindow().setNavigationBarColor(latar);
            getWindow().setBackgroundDrawable(new ColorDrawable(latar));
            int f = 0;
            if (Color.luminance(bar) > 0.5f) f |= View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR;
            if (Color.luminance(latar) > 0.5f) f |= View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR;
            getWindow().getDecorView().setSystemUiVisibility(f);
        });
    }

    public String konfigurasi() throws JSONException {
        Configuration k = getResources().getConfiguration();
        JSONObject d = new JSONObject();
        d.put("dark_mode", (k.uiMode & Configuration.UI_MODE_NIGHT_MASK) == Configuration.UI_MODE_NIGHT_YES);
        d.put("screenwidth", k.screenWidthDp);
        d.put("screenheight", k.screenHeightDp);
        d.put("density", getResources().getDisplayMetrics().density);
        return d.toString();
    }

    public void tutupPapanKetik() {
        utama.post(() -> getSystemService(InputMethodManager.class).hideSoftInputFromWindow(getWindow().getDecorView().getWindowToken(), 0));
    }

    /** Returns only when the window is really gone (at most 3 s): Python may end the process right after this. */
    public void selesai() throws InterruptedException {
        utama.post(this::finish);
        for (int i = 0; i < 60 && !isDestroyed(); i++) Thread.sleep(50);
    }

    public int buat(String jenis, int induk, String opsi) throws JSONException {
        JSONObject o = new JSONObject(opsi);
        int id = nomor.getAndIncrement();
        utama.post(() -> {
            View x;
            switch (jenis) {
                case "linear": {
                    LinearLayout l = new LinearLayout(this);
                    l.setOrientation(o.optBoolean("vertical", true) ? LinearLayout.VERTICAL : LinearLayout.HORIZONTAL);
                    l.setBaselineAligned(false);
                    x = l;
                    break;
                }
                case "edit": {
                    EditText e = new EditText(this);
                    if (o.optBoolean("singleline")) {
                        e.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
                        e.setSingleLine(true);
                    }
                    e.setText(o.optString("text"));
                    x = e;
                    break;
                }
                case "tarik": {
                    SwipeRefreshLayout s = new SwipeRefreshLayout(this);
                    s.setColorSchemeColors(aksen);
                    s.setProgressBackgroundColorSchemeColor(kartu);
                    s.setOnRefreshListener(() -> kirim("refresh", "id", id));
                    x = s;
                    break;
                }
                case "gulung":
                    x = new NestedScrollView(this);
                    break;
                case "gambar": {
                    ImageView g = new ImageView(this);
                    g.setScaleType(ImageView.ScaleType.FIT_XY);
                    x = g;
                    break;
                }
                default:
                    throw new IllegalArgumentException(jenis);
            }
            v.put(id, x);
            x.setTag(id);
            if (induk < 0) {
                setContentView(x);
                return;
            }
            View p = v.get(induk);
            int penuh = ViewGroup.LayoutParams.MATCH_PARENT, isi = ViewGroup.LayoutParams.WRAP_CONTENT;
            if (p instanceof LinearLayout) {
                boolean tegak = ((LinearLayout) p).getOrientation() == LinearLayout.VERTICAL;
                ((LinearLayout) p).addView(x, new LinearLayout.LayoutParams(tegak && !(x instanceof ImageView) ? penuh : isi, isi, 0));
            } else if (p instanceof NestedScrollView) {
                ((NestedScrollView) p).addView(x, new NestedScrollView.LayoutParams(penuh, isi));
            } else if (p != null) {
                ((ViewGroup) p).addView(x, new ViewGroup.LayoutParams(penuh, penuh));
            }
        });
        return id;
    }

    private void lupakan(View x) {
        if (x.getTag() instanceof Integer) v.remove((Integer) x.getTag());
        if (x instanceof ViewGroup)
            for (int i = 0; i < ((ViewGroup) x).getChildCount(); i++) lupakan(((ViewGroup) x).getChildAt(i));
    }

    public void hapus(int id) {
        pada(id, x -> {
            lupakan(x);
            if (x.getParent() instanceof ViewGroup) ((ViewGroup) x.getParent()).removeView(x);
        });
    }

    public void tampak(int id, int t) {
        pada(id, x -> x.setVisibility(t == 2 ? View.VISIBLE : t == 1 ? View.INVISIBLE : View.GONE));
    }

    public void berat(int id, float b) {
        pada(id, x -> {
            if (x.getLayoutParams() instanceof LinearLayout.LayoutParams) {
                ((LinearLayout.LayoutParams) x.getLayoutParams()).weight = b;
                x.requestLayout();
            }
        });
    }

    /** -9 = leave as it is */
    public void ukuran(int id, int w, int h, boolean px) {
        pada(id, x -> {
            ViewGroup.LayoutParams p = x.getLayoutParams();
            if (p == null) return;
            if (w != -9) p.width = px ? w : dp(w);
            if (h != -9) p.height = px ? h : dp(h);
            x.setLayoutParams(p);
        });
    }

    public void tepi(int id, int m, String sisi) {
        pada(id, x -> {
            if (!(x.getLayoutParams() instanceof ViewGroup.MarginLayoutParams)) return;
            ViewGroup.MarginLayoutParams p = (ViewGroup.MarginLayoutParams) x.getLayoutParams();
            int n = dp(m);
            if (sisi.isEmpty() || sisi.equals("left")) p.leftMargin = n;
            if (sisi.isEmpty() || sisi.equals("right")) p.rightMargin = n;
            if (sisi.isEmpty() || sisi.equals("top")) p.topMargin = n;
            if (sisi.isEmpty() || sisi.equals("bottom")) p.bottomMargin = n;
            x.setLayoutParams(p);
        });
    }

    public int[] dimensi(int id) {
        return minta(() -> {
            View x = v.get(id);
            return x == null ? new int[]{0, 0} : new int[]{x.getWidth(), x.getHeight()};
        }, new int[]{0, 0});
    }

    public void kirimKlik(int id, boolean ya) {
        pada(id, x -> {
            x.setOnClickListener(ya ? y -> kirim("click", "id", id) : null);
            x.setClickable(ya);
        });
    }

    public void fokus(int id, boolean papanKetik) {
        pada(id, x -> {
            x.requestFocus();
            if (papanKetik) x.post(() -> getSystemService(InputMethodManager.class).showSoftInput(x, 0));
        });
    }

    public void teks(int id, String s) {
        this.<TextView>pada(id, x -> x.setText(s));
    }

    public void warnaTeks(int id, int w) {
        this.<TextView>pada(id, x -> x.setTextColor(w));
    }

    public void ukuranTeks(int id, float sp) {
        this.<TextView>pada(id, x -> x.setTextSize(TypedValue.COMPLEX_UNIT_SP, sp));
    }

    public void kirimTeks(int id, boolean ya) {
        if (ya) this.<TextView>pada(id, x -> x.addTextChangedListener(new TextWatcher() {
            @Override
            public void beforeTextChanged(CharSequence s, int a, int n, int m) {
            }

            @Override
            public void onTextChanged(CharSequence s, int a, int n, int m) {
            }

            @Override
            public void afterTextChanged(Editable s) {
                kirim("text", "id", id, "text", s.toString());
            }
        }));
    }

    public void menyegarkan(int id, boolean ya) {
        this.<SwipeRefreshLayout>pada(id, x -> x.setRefreshing(ya));
    }

    public int[] posisi(int id) {
        return minta(() -> {
            View x = v.get(id);
            return x == null ? new int[]{0, 0} : new int[]{x.getScrollX(), x.getScrollY()};
        }, new int[]{0, 0});
    }

    public void gulirKe(int id, int x, int y, boolean halus) {
        this.<NestedScrollView>pada(id, g -> g.post(() -> {
            if (halus) g.smoothScrollTo(x, y);
            else g.scrollTo(x, y);
        }));
    }

    public void gambar(int id, byte[] png) {
        Bitmap b = BitmapFactory.decodeByteArray(png, 0, png.length);
        this.<ImageView>pada(id, x -> x.setImageBitmap(b));
    }

    public int buatPeta(int w, int h) {
        Bitmap b = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888);
        int id = nomor.getAndIncrement();
        utama.post(() -> peta.put(id, b));
        return id;
    }

    public void isiPeta(int id, byte[] rgba) {
        utama.post(() -> peta.get(id).copyPixelsFromBuffer(ByteBuffer.wrap(rgba)));
    }

    public void pakaiPeta(int id, int idPeta) {
        this.<ImageView>pada(id, x -> x.setImageBitmap(peta.get(idPeta)));
    }

    public void segarkan(int id) {
        pada(id, View::invalidate);
    }
}
