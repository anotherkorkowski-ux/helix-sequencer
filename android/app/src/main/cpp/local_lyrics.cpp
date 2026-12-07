#include "whisper.h"
#include <algorithm>
#include <chrono>
#include <cstdint>
#include <fstream>
#include <memory>
#include <vector>
#ifdef __ANDROID__
#include <jni.h>
#endif

namespace {
using Clock = std::chrono::steady_clock;
constexpr std::streamoff max_bytes = 600 * WHISPER_SAMPLE_RATE * sizeof(float);

int recognize(const char *model, const char *pcm, const char *out, int threads, int budget_seconds) {
    if (!model || !pcm || !out) return 1;
    std::ifstream input(pcm, std::ios::binary | std::ios::ate);
    const auto bytes = input.tellg();
    if (bytes <= 0 || bytes > max_bytes || bytes % sizeof(float)) return 2;
    input.seekg(0);
    std::vector<float> audio(static_cast<size_t>(bytes) / sizeof(float));
    if (!input.read(reinterpret_cast<char *>(audio.data()), bytes)) return 2;

    auto ctx_params = whisper_context_default_params();
    ctx_params.use_gpu = false;
    std::unique_ptr<whisper_context, decltype(&whisper_free)> ctx(
        whisper_init_from_file_with_params(model, ctx_params), whisper_free);
    if (!ctx) return 3;
    auto params = whisper_full_default_params(WHISPER_SAMPLING_GREEDY);
    params.n_threads = std::clamp(threads, 1, 4);
    params.language = "en";
    params.no_context = true;
    params.print_progress = false;
    params.print_realtime = false;
    params.print_timestamps = false;
    params.token_timestamps = true;
    params.temperature_inc = 0.0f;
    auto deadline = Clock::now() + std::chrono::seconds(std::clamp(budget_seconds, 1, 300));
    params.abort_callback_user_data = &deadline;
    params.abort_callback = [](void *p) { return Clock::now() >= *static_cast<Clock::time_point *>(p); };
    if (whisper_full(ctx.get(), params, audio.data(), static_cast<int>(audio.size())) != 0
        || Clock::now() >= deadline) return 4;

    std::ofstream output(out, std::ios::binary | std::ios::trunc);
    if (!output) return 5;
    output << "HELIX_LYRIC_TOKENS_V1\n";
    constexpr char hex[] = "0123456789abcdef";
    for (int i = 0; i < whisper_full_n_segments(ctx.get()); ++i) {
        auto start = whisper_full_get_segment_t0(ctx.get(), i);
        auto end = whisper_full_get_segment_t1(ctx.get(), i);
        if (whisper_full_get_segment_no_speech_prob(ctx.get(), i) > 0.6f) continue;
        for (int j = 0; j < whisper_full_n_tokens(ctx.get(), i); ++j) {
            const auto t = whisper_full_get_token_data(ctx.get(), i, j);
            if (t.id >= whisper_token_eot(ctx.get())) continue;
            output << i << '\t' << start << '\t' << end << '\t' << t.t0 << '\t' << t.t1 << '\t' << t.p << '\t';
            auto s = reinterpret_cast<const unsigned char *>(whisper_full_get_token_text(ctx.get(), i, j));
            if (s) for (; *s; ++s) output << hex[*s >> 4] << hex[*s & 15];
            output << '\n';
        }
    }
    output.close();
    return output ? 0 : 5;
}
}

#ifdef __ANDROID__
extern "C" JNIEXPORT jint JNICALL
Java_org_helixsequencer_android_LocalLyrics_recognizeNative(
        JNIEnv *env, jclass, jstring model, jstring pcm, jstring out, jint threads, jint budget) {
    const char *m = env->GetStringUTFChars(model, nullptr);
    const char *p = m ? env->GetStringUTFChars(pcm, nullptr) : nullptr;
    const char *o = p ? env->GetStringUTFChars(out, nullptr) : nullptr;
    int status;
    try { status = recognize(m, p, o, threads, budget); }
    catch (...) { status = 6; }
    if (o) env->ReleaseStringUTFChars(out, o);
    if (p) env->ReleaseStringUTFChars(pcm, p);
    if (m) env->ReleaseStringUTFChars(model, m);
    return status;
}
#else
int main(int argc, char **argv) {
    return argc == 4 ? recognize(argv[1], argv[2], argv[3], 4, 300) : 64;
}
#endif
