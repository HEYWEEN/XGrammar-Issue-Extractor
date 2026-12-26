#pragma once

#include "grammar.hpp"

#include <string_view>

namespace xgrammar_issue {

using Stack = std::vector<NodeId>;

struct ParseState {
    std::vector<Stack> active;
    bool complete = false;

    bool viable() const {
        return complete || !active.empty();
    }
};

enum class LocalMatch { accept, reject, needs_caller };

class Matcher {
public:
    explicit Matcher(std::shared_ptr<const Grammar> grammar);

    bool allows(std::string_view bytes) const;
    bool accept(std::string_view bytes);
    bool can_end() const {
        return state_.complete;
    }
    const ParseState& state() const {
        return state_;
    }

    // Local results must be unioned across all active stacks in the closure.
    // A rejection here does not exclude a zero-byte return to another stack.
    LocalMatch classify(NodeId node, std::string_view bytes) const;
    bool allows_from(const Stack& stack, std::string_view bytes) const;

private:
    ParseState close(std::vector<Stack> pending) const;
    ParseState advance(const ParseState& state, Byte byte) const;
    ParseState consume(const ParseState& state, std::string_view bytes) const;

    std::shared_ptr<const Grammar> grammar_;
    ParseState state_;
};

} // namespace xgrammar_issue
