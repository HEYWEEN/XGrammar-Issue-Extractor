#include "token_decoder.hpp"

#include <algorithm>
#include <chrono>
#include <limits>
#include <stdexcept>
#include <utility>

namespace xgrammar_issue {
namespace {

void set_bit(std::vector<Byte>& bits, TokenId id) {
    bits[id / 8] |= static_cast<Byte>(1u << (id % 8));
}

void clear_bit(std::vector<Byte>& bits, TokenId id) {
    bits[id / 8] &= static_cast<Byte>(~(1u << (id % 8)));
}

} // namespace

CompiledDecoder::CompiledDecoder(std::shared_ptr<const Grammar> grammar, Vocabulary vocabulary,
                                 std::vector<TokenId> stop_tokens, MaskMode mode,
                                 CachePolicy policy)
    : grammar_(std::move(grammar)), vocabulary_(std::move(vocabulary)),
      stop_ids_(std::move(stop_tokens)), mode_(mode), policy_(policy),
      cache_(mode == MaskMode::scan ? 0 : grammar_->nodes.size()) {
    if (mode == MaskMode::scan && policy != CachePolicy::eager) {
        throw std::invalid_argument("scan does not use a cache policy");
    }
    if (vocabulary_.empty() || vocabulary_.size() > std::numeric_limits<TokenId>::max()) {
        throw std::invalid_argument("invalid vocabulary size");
    }
    std::sort(stop_ids_.begin(), stop_ids_.end());
    stop_ids_.erase(std::unique(stop_ids_.begin(), stop_ids_.end()), stop_ids_.end());
    if (stop_ids_.empty() || stop_ids_.back() >= vocabulary_.size()) {
        throw std::invalid_argument("at least one in-range stop token is required");
    }

    ordinary_mask_.resize((vocabulary_.size() + 7) / 8);
    for (TokenId id = 0; id < vocabulary_.size(); ++id) {
        if (vocabulary_[id] && !vocabulary_[id]->empty() && !is_stop(id)) {
            ordinary_ids_.push_back(id);
            set_bit(ordinary_mask_, id);
        }
    }
    if (ordinary_ids_.empty()) {
        throw std::invalid_argument("the vocabulary contains no ordinary tokens");
    }

    if (mode_ != MaskMode::scan) {
        Matcher matcher(grammar_);
        stats_.build_ns.resize(cache_.size());
        for (NodeId node = 0; node < grammar_->nodes.size(); ++node) {
            if (grammar_->nodes[node].bytes.empty()) {
                continue;
            }
            ++stats_.eligible_nodes;
            if (policy_ == CachePolicy::eager) {
                build_slot(matcher, node);
            }
        }
    }
}

CompiledDecoder::Entry CompiledDecoder::compile_entry(const Matcher& matcher, NodeId node) const {
    std::vector<TokenId> accepted;
    std::vector<TokenId> rejected;
    Entry entry;
    for (const TokenId id : ordinary_ids_) {
        switch (matcher.classify(node, *vocabulary_[id])) {
        case LocalMatch::accept:
            accepted.push_back(id);
            break;
        case LocalMatch::reject:
            rejected.push_back(id);
            break;
        case LocalMatch::needs_caller:
            entry.uncertain.push_back(id);
            break;
        }
    }

    // Every representation retains the same uncertain IDs. Compare only the rest.
    const auto bitmap_cost = ordinary_mask_.size();
    const auto accept_cost = accepted.size() * sizeof(TokenId);
    const auto reject_cost = rejected.size() * sizeof(TokenId);
    if (mode_ == MaskMode::adaptive && std::min(accept_cost, reject_cost) < bitmap_cost) {
        if (accept_cost <= reject_cost) {
            entry.representation = Representation::accept_list;
            entry.known = std::move(accepted);
        } else {
            entry.representation = Representation::reject_list;
            entry.known = std::move(rejected);
        }
    } else {
        entry.bitmap.resize(bitmap_cost);
        for (TokenId id : accepted) {
            set_bit(entry.bitmap, id);
        }
    }
    return entry;
}

void CompiledDecoder::build_slot(const Matcher& matcher, NodeId node) const {
    using Clock = std::chrono::steady_clock;
    const auto start = Clock::now();
    auto& entry = cache_[node].entry;
    entry = compile_entry(matcher, node);
    const auto elapsed = Clock::now() - start;

    // Different nodes may be built in parallel. Publish only successful builds.
    std::lock_guard<std::mutex> lock(stats_mutex_);
    stats_.build_ns[node] = std::chrono::duration_cast<std::chrono::nanoseconds>(elapsed).count();
    switch (entry.representation) {
    case Representation::bitmap:
        ++stats_.bitmaps;
        break;
    case Representation::accept_list:
        ++stats_.accept_lists;
        break;
    case Representation::reject_list:
        ++stats_.reject_lists;
        break;
    }
    stats_.payload_bytes +=
        entry.bitmap.size() + sizeof(TokenId) * (entry.known.size() + entry.uncertain.size());
}

const CompiledDecoder::Entry& CompiledDecoder::entry_for(const Matcher& matcher,
                                                         NodeId node) const {
    auto& slot = cache_[node];
    if (policy_ == CachePolicy::lazy) {
        // classify() starts from the node alone. No session state enters the cache.
        std::call_once(slot.initialized, [&] {
            build_slot(matcher, node);
        });
    }
    return slot.entry;
}

CacheStats CompiledDecoder::cache_stats() const {
    std::lock_guard<std::mutex> lock(stats_mutex_);
    return stats_;
}

void CompiledDecoder::prewarm(const std::vector<NodeId>& nodes) const {
    if (policy_ != CachePolicy::lazy) {
        throw std::invalid_argument("prewarming requires a lazy cache");
    }
    for (NodeId node : nodes) {
        if (node >= cache_.size() || grammar_->nodes[node].bytes.empty()) {
            throw std::invalid_argument("node has no cache entry");
        }
    }
    Matcher matcher(grammar_);
    for (NodeId node : nodes) {
        entry_for(matcher, node);
    }
}

bool CompiledDecoder::is_stop(TokenId id) const {
    return std::binary_search(stop_ids_.begin(), stop_ids_.end(), id);
}

bool CompiledDecoder::push(Matcher& matcher, TokenId id) const {
    if (id >= vocabulary_.size() || !vocabulary_[id] || vocabulary_[id]->empty() || is_stop(id)) {
        return false;
    }
    return matcher.accept(*vocabulary_[id]);
}

void CompiledDecoder::merge(const Entry& entry, const Matcher& matcher, const Stack& stack,
                            TokenMask& mask, std::vector<Byte>& scratch) const {
    switch (entry.representation) {
    case Representation::bitmap:
        scratch = entry.bitmap;
        break;
    case Representation::accept_list:
        std::fill(scratch.begin(), scratch.end(), 0);
        for (TokenId id : entry.known) {
            set_bit(scratch, id);
        }
        break;
    case Representation::reject_list:
        scratch = ordinary_mask_;
        for (TokenId id : entry.known) {
            clear_bit(scratch, id);
        }
        for (TokenId id : entry.uncertain) {
            clear_bit(scratch, id);
        }
        break;
    }
    for (TokenId id : entry.uncertain) {
        ++mask.runtime_checks;
        if (matcher.allows_from(stack, *vocabulary_[id])) {
            set_bit(scratch, id);
        }
    }
    for (std::size_t i = 0; i < scratch.size(); ++i) {
        mask.bits[i] |= scratch[i];
    }
}

TokenMask CompiledDecoder::mask(const Matcher& matcher) const {
    TokenMask result{std::vector<Byte>(ordinary_mask_.size())};
    if (mode_ == MaskMode::scan) {
        for (TokenId id : ordinary_ids_) {
            if (matcher.allows(*vocabulary_[id])) {
                set_bit(result.bits, id);
            }
        }
        result.runtime_checks = ordinary_ids_.size();
    } else {
        std::vector<Byte> scratch(result.bits.size());
        for (const auto& stack : matcher.state().active) {
            merge(entry_for(matcher, stack.back()), matcher, stack, result, scratch);
        }
    }
    if (matcher.can_end()) {
        for (TokenId id : stop_ids_) {
            set_bit(result.bits, id);
        }
    }
    return result;
}

DecoderSession::DecoderSession(std::shared_ptr<const CompiledDecoder> decoder)
    : decoder_(std::move(decoder)), matcher_(decoder_->grammar()) {}

std::vector<NodeId> DecoderSession::active_nodes() const {
    std::vector<NodeId> nodes;
    for (const auto& stack : matcher_.state().active) {
        nodes.push_back(stack.back());
    }
    return nodes;
}

TokenMask DecoderSession::mask() const {
    if (terminated_) {
        throw std::logic_error("cannot generate a mask after accepting a stop token");
    }
    return decoder_->mask(matcher_);
}

bool DecoderSession::accept(TokenId id) {
    if (terminated_) {
        return false;
    }
    if (decoder_->is_stop(id)) {
        if (!matcher_.can_end()) {
            return false;
        }
        terminated_ = true;
        return true;
    }
    return decoder_->push(matcher_, id);
}

} // namespace xgrammar_issue
