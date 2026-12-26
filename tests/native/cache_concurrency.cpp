#include "token_decoder.hpp"

#include <future>
#include <stdexcept>
#include <vector>

using namespace xgrammar_issue;

namespace {

void check(bool condition) {
    if (!condition) {
        throw std::runtime_error("concurrent lazy cache diverged from a full scan");
    }
}

} // namespace

int main() {
    CompiledDecoder::Vocabulary vocab = {"[1", "{\"count\":1", "23]", "23}", " ", std::nullopt};
    const std::vector<TokenId> stops{5};
    auto shared = std::make_shared<CompiledDecoder>(json_grammar(), vocab, stops,
                                                    MaskMode::adaptive, CachePolicy::lazy);
    auto scan = std::make_shared<CompiledDecoder>(json_grammar(), vocab, stops, MaskMode::scan);
    std::promise<void> ready;
    auto start = ready.get_future().share();
    std::vector<std::future<void>> workers;
    for (TokenId i = 0; i < 8; ++i) {
        workers.push_back(std::async(std::launch::async, [&, i] {
            const TokenId branch = i % 2;
            DecoderSession actual(shared);
            DecoderSession expected(scan);
            start.wait();
            for (TokenId id : {branch, branch + 2, 4u, stops.front()}) {
                check(actual.mask().bits == expected.mask().bits);
                check(actual.accept(id) && expected.accept(id));
                check(actual.can_end() == expected.can_end());
                const auto snapshot = shared->cache_stats();
                check(snapshot.accept_lists + snapshot.reject_lists + snapshot.bitmaps <=
                      snapshot.eligible_nodes);
            }
            check(actual.terminated());
        }));
    }
    ready.set_value();
    for (auto& worker : workers) {
        worker.get();
    }
    const auto stats = shared->cache_stats();
    std::size_t built = 0;
    for (const auto& duration : stats.build_ns) {
        if (duration.has_value()) {
            ++built;
        }
    }
    check(built > 0 && built == stats.accept_lists + stats.reject_lists + stats.bitmaps);
}
