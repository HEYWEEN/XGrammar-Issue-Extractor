#pragma once

#include "matcher.hpp"

#include <cstdint>
#include <memory>
#include <mutex>
#include <optional>
#include <string>
#include <vector>

namespace xgrammar_issue {

using TokenId = std::uint32_t;

enum class MaskMode { scan, fixed, adaptive };
enum class CachePolicy { eager, lazy };

struct TokenMask {
    std::vector<Byte> bits;
    std::size_t runtime_checks = 0;
};

struct CacheStats {
    std::size_t payload_bytes = 0;
    std::size_t accept_lists = 0;
    std::size_t reject_lists = 0;
    std::size_t bitmaps = 0;
    std::size_t eligible_nodes = 0;
    std::vector<std::optional<std::int64_t>> build_ns;
};

class CompiledDecoder {
public:
    using Vocabulary = std::vector<std::optional<std::string>>;

    CompiledDecoder(std::shared_ptr<const Grammar> grammar, Vocabulary vocabulary,
                    std::vector<TokenId> stop_tokens, MaskMode mode,
                    CachePolicy policy = CachePolicy::eager);

    TokenMask mask(const Matcher& matcher) const;
    bool push(Matcher& matcher, TokenId id) const;
    bool is_stop(TokenId id) const;
    std::shared_ptr<const Grammar> grammar() const {
        return grammar_;
    }
    CacheStats cache_stats() const;
    void prewarm(const std::vector<NodeId>& nodes) const;

private:
    enum class Representation { bitmap, accept_list, reject_list };

    struct Entry {
        Representation representation = Representation::bitmap;
        std::vector<TokenId> known;
        std::vector<TokenId> uncertain;
        std::vector<Byte> bitmap;
    };

    struct Slot {
        std::once_flag initialized;
        Entry entry;
    };

    Entry compile_entry(const Matcher& matcher, NodeId node) const;
    void build_slot(const Matcher& matcher, NodeId node) const;
    const Entry& entry_for(const Matcher& matcher, NodeId node) const;
    void merge(const Entry& entry, const Matcher& matcher, const Stack& stack, TokenMask& mask,
               std::vector<Byte>& scratch) const;

    std::shared_ptr<const Grammar> grammar_;
    Vocabulary vocabulary_;
    std::vector<TokenId> ordinary_ids_;
    std::vector<TokenId> stop_ids_;
    std::vector<Byte> ordinary_mask_;
    MaskMode mode_;
    CachePolicy policy_;
    // Slots never move after construction. Each published entry is immutable.
    mutable std::vector<Slot> cache_;
    mutable std::mutex stats_mutex_;
    mutable CacheStats stats_;
};

class DecoderSession {
public:
    explicit DecoderSession(std::shared_ptr<const CompiledDecoder> decoder);
    std::vector<NodeId> active_nodes() const;
    TokenMask mask() const;
    bool accept(TokenId id);
    bool can_end() const {
        return matcher_.can_end();
    }
    bool terminated() const {
        return terminated_;
    }

private:
    std::shared_ptr<const CompiledDecoder> decoder_;
    Matcher matcher_;
    bool terminated_ = false;
};

} // namespace xgrammar_issue
