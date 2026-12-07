package org.helixsequencer.android;

import android.content.Context;
import androidx.test.platform.app.InstrumentationRegistry;
import org.junit.Test;
import org.junit.Assume;
import java.io.File;
import java.nio.file.Files;
import static org.junit.Assert.*;

public class LocalLyricsTest {
    @Test public void packagedModelAndJniAcceptQuietPcmWithoutCreatingWords() throws Exception {
        Context app = InstrumentationRegistry.getInstrumentation().getTargetContext();
        boolean included = LocalLyrics.included(app);
        if ("true".equals(InstrumentationRegistry.getArguments().getString("requireOfflineLyrics")))
            assertTrue("Packaged lyric model must not be skipped in Android CI", included);
        Assume.assumeTrue(included);
        File pcm = File.createTempFile("quiet-", ".pcm", app.getCacheDir());
        File tokens = File.createTempFile("quiet-", ".tokens", app.getCacheDir());
        try {
            Files.write(pcm.toPath(), new byte[16000 * 4 * 3]);
            assertEquals(0, LocalLyrics.recognize(app, pcm.getPath(), tokens.getPath()));
            assertEquals("HELIX_LYRIC_TOKENS_V1\n", new String(Files.readAllBytes(tokens.toPath()), java.nio.charset.StandardCharsets.US_ASCII));
        } finally {
            pcm.delete(); tokens.delete();
        }
    }
}
