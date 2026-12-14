// test_ds41_mmq_iq1m - an IQ1_M matrix times F32 columns on the GPU (ggml_mul_mat) against a double reference on the
// host.  Run it with and without ALMOND_MMQ_IQ1M=1: on, ggml's MMQ takes IQ1_M in Q6_K's tile layout
// (ggml_cuda_mmq_load_tiles_iq1_m); off, the stock path.  The blocks are random bit patterns with a fixed block scale, so
// every grid entry, delta sign and sub-scale occurs.  It prints the largest error relative to the row's sum of |terms|
// and writes the result to OUT.f32 so the two runs can be compared.  The tolerance is the q8_1 activation rounding both
// paths share (~1e-2 of sum |terms|); a wrong layout gives errors of order 1.
#include "ggml-alloc.h"
#include "ggml-backend.h"
#include "ggml-cuda.h"
#include "ggml.h"

#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <random>
#include <vector>

int main(int argc, char ** argv) {
    ggml_backend_t be = ggml_backend_cuda_init(0);
    if (!be) { std::printf("no GPU backend\n"); return 2; }
    const int64_t K = 2304, M = 384, N = 600;   // DeepSeek's down projection shape; N past every MMQ threshold, not a tile multiple
    const size_t bs = ggml_type_size(GGML_TYPE_IQ1_M), nb = (size_t) (K / ggml_blck_size(GGML_TYPE_IQ1_M));
    std::mt19937_64 rng(20261214);
    std::uniform_int_distribution<int> byte(0, 255);
    std::vector<uint8_t> w((size_t) M * nb * bs);
    const uint16_t dh = ggml_fp32_to_fp16(0.0123f);
    for (size_t b = 0; b < (size_t) M * nb; ++b) {
        uint8_t * blk = w.data() + b * bs;
        for (size_t i = 0; i < bs; ++i) blk[i] = (uint8_t) byte(rng);
        // the block scale is the top nibble of the four 16-bit scale words (iq1m_scale_t): set it, keep the sub-scales
        uint16_t sc[4];
        std::memcpy(sc, blk + bs - 8, 8);
        for (int j = 0; j < 4; ++j) sc[j] = (uint16_t) ((sc[j] & 0x0FFF) | (((dh >> (4 * j)) & 0xF) << 12));
        std::memcpy(blk + bs - 8, sc, 8);
    }
    std::normal_distribution<float> nd(0.0f, 1.0f);
    std::vector<float> x((size_t) K * N);
    for (auto & v : x) v = nd(rng);

    // reference: ggml's own CPU dequantization of the same bytes, products in double
    std::vector<float> wf((size_t) M * K);
    ggml_get_type_traits(GGML_TYPE_IQ1_M)->to_float(w.data(), wf.data(), M * K);

    ggml_init_params ip = { ggml_tensor_overhead() * 8 + ggml_graph_overhead(), nullptr, true };
    ggml_context * c = ggml_init(ip);
    ggml_tensor * tw = ggml_new_tensor_2d(c, GGML_TYPE_IQ1_M, K, M);
    ggml_tensor * tx = ggml_new_tensor_2d(c, GGML_TYPE_F32, K, N);
    ggml_tensor * ty = ggml_mul_mat(c, tw, tx);
    ggml_set_output(ty);
    ggml_cgraph * gf = ggml_new_graph(c);
    ggml_build_forward_expand(gf, ty);
    ggml_backend_buffer_t buf = ggml_backend_alloc_ctx_tensors(c, be);
    ggml_backend_tensor_set(tw, w.data(), 0, w.size());
    ggml_backend_tensor_set(tx, x.data(), 0, x.size() * 4);
    ggml_backend_graph_compute(be, gf);
    std::vector<float> y((size_t) M * N);
    ggml_backend_tensor_get(ty, y.data(), 0, y.size() * 4);

    double worst = 0.0, mean = 0.0;
    int64_t bad = 0;
    for (int64_t n = 0; n < N; ++n)
        for (int64_t m = 0; m < M; ++m) {
            double s = 0.0, sa = 0.0;
            for (int64_t k = 0; k < K; ++k) {
                const double t = (double) wf[(size_t) (m * K + k)] * (double) x[(size_t) (n * K + k)];
                s += t; sa += std::fabs(t);
            }
            const float got = y[(size_t) (n * M + m)];
            if (!std::isfinite(got)) { ++bad; continue; }
            const double rel = std::fabs((double) got - s) / std::max(sa, 1e-30);
            worst = std::max(worst, rel);
            mean += rel;
        }
    mean /= (double) (M * N);
    std::printf("IQ1_M mul_mat %s: %lld x %lld x %lld, error / sum|terms| worst %.3e mean %.3e, non-finite %lld\n",
                std::getenv("ALMOND_MMQ_IQ1M") ? "ALMOND_MMQ_IQ1M" : "stock", (long long) M, (long long) K, (long long) N,
                worst, mean, (long long) bad);
    if (argc > 1) { FILE * f = std::fopen(argv[1], "wb"); std::fwrite(y.data(), 4, y.size(), f); std::fclose(f); }
    ggml_backend_buffer_free(buf);
    ggml_free(c);
    ggml_backend_free(be);
    return worst < 2e-2 && bad == 0 ? 0 : 1;
}
