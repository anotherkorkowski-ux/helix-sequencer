package org.helixsequencer.android;

import android.content.Context;
import java.io.*;
import java.nio.file.*;
import java.security.MessageDigest;

/** Only a packaged checkpoint is accepted; sequencing never fetches one. */
final class LocalLyrics {
    private static final String ASSET = "ggml-tiny.en-q5_1.bin";
    private static final long SIZE = 32166155;
    private static final String SHA = "c77c5766f1cef09b6b7d47f21b546cbddd4157886b3b5d6d4f709e91e66c7c2b";

    private static native int recognizeNative(String model, String pcm, String tokens, int threads, int budget);

    static boolean included(Context context) {
        try (InputStream in = context.getAssets().open(ASSET)) { return true; }
        catch (IOException e) { return false; }
    }

    static int recognize(Context context, String pcm, String tokens) throws Exception {
        if (!included(context)) return -1;
        System.loadLibrary("helix_lyrics");
        File model = new File(context.getFilesDir(), SHA + ".bin");
        if (model.length() != SIZE) {
            File tmp = new File(model.getPath() + ".tmp");
            try (InputStream in = context.getAssets().open(ASSET);
                 OutputStream out = new FileOutputStream(tmp)) {
                MessageDigest digest = MessageDigest.getInstance("SHA-256");
                byte[] buf = new byte[65536];
                int n;
                long copied = 0;
                while ((n = in.read(buf)) != -1) {
                    if ((copied += n) > SIZE) throw new IOException("Unexpected lyric model size");
                    digest.update(buf, 0, n);
                    out.write(buf, 0, n);
                }
                StringBuilder checksum = new StringBuilder();
                for (byte b : digest.digest()) checksum.append(String.format(java.util.Locale.ROOT, "%02x", b & 255));
                if (copied != SIZE || !SHA.contentEquals(checksum))
                    throw new IOException("Lyric model checksum did not match");
            } catch (Exception e) {
                tmp.delete();
                throw e;
            }
            Files.move(tmp.toPath(), model.toPath(), StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
        }
        return recognizeNative(model.getPath(), pcm, tokens, Math.min(4, Runtime.getRuntime().availableProcessors()), 300);
    }
}
