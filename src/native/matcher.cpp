#include "matcher.hpp"

#include <algorithm>
#include <utility>

namespace xgrammar_issue {
namespace {

void append_if_new(std::vector<Stack>& states, Stack stack) {
    if (std::find(states.begin(), states.end(), stack) == states.end()) {
        states.push_back(std::move(stack));
    }
}

} // namespace

Matcher::Matcher(std::shared_ptr<const Grammar> grammar) : grammar_(std::move(grammar)) {
    state_ = close({Stack{grammar_->entry}});
}

ParseState Matcher::close(std::vector<Stack> pending) const {
    ParseState result;
    // Calls and returns can append new stacks without consuming a byte.
    // Copy the current stack because appending can reallocate pending.
    for (std::size_t i = 0; i < pending.size(); ++i) {
        Stack stack = pending[i];
        const Node& node = grammar_->nodes[stack.back()];
        if (!node.bytes.empty()) {
            result.active.push_back(stack);
        }
        for (const auto& call : node.calls) {
            Stack child = stack;
            child.back() = call.resume;
            child.push_back(call.entry);
            append_if_new(pending, std::move(child));
        }
        if (node.accepting) {
            stack.pop_back();
            if (stack.empty()) {
                result.complete = true;
            } else {
                append_if_new(pending, std::move(stack));
            }
        }
    }
    return result;
}

ParseState Matcher::advance(const ParseState& state, Byte byte) const {
    std::vector<Stack> pending;
    for (const auto& stack : state.active) {
        for (const auto& edge : grammar_->nodes[stack.back()].bytes) {
            if (edge.characters.test(byte)) {
                Stack next = stack;
                next.back() = edge.next;
                append_if_new(pending, std::move(next));
            }
        }
    }
    return close(std::move(pending));
}

ParseState Matcher::consume(const ParseState& state, std::string_view bytes) const {
    ParseState current = state;
    for (char byte : bytes) {
        current = advance(current, static_cast<Byte>(byte));
        if (!current.viable()) {
            break;
        }
    }
    return current;
}

bool Matcher::allows(std::string_view bytes) const {
    return consume(state_, bytes).viable();
}

bool Matcher::accept(std::string_view bytes) {
    ParseState next = consume(state_, bytes);
    if (!next.viable()) {
        return false;
    }
    state_ = std::move(next);
    return true;
}

bool Matcher::allows_from(const Stack& stack, std::string_view bytes) const {
    return consume(close({stack}), bytes).viable();
}

LocalMatch Matcher::classify(NodeId node, std::string_view bytes) const {
    ParseState partial = close({Stack{node}});
    // The full state's closure already includes every caller reachable
    // without consuming a byte. Only returns *inside* this token need a
    // caller check when the local match fails.
    partial.complete = false;
    bool returned_with_bytes_left = false;
    for (char byte : bytes) {
        returned_with_bytes_left = returned_with_bytes_left || partial.complete;
        partial = advance(partial, static_cast<Byte>(byte));
        if (!partial.viable()) {
            break;
        }
    }
    if (partial.viable()) {
        return LocalMatch::accept;
    }
    return returned_with_bytes_left ? LocalMatch::needs_caller : LocalMatch::reject;
}

} // namespace xgrammar_issue
