#pragma once

#include <bitset>
#include <cstddef>
#include <memory>
#include <string_view>
#include <vector>

namespace xgrammar_issue {

using NodeId = std::size_t;
using Byte = unsigned char;

struct ByteEdge {
    std::bitset<256> characters;
    NodeId next;
};

struct CallEdge {
    NodeId entry;
    NodeId resume;
};

struct Node {
    std::vector<ByteEdge> bytes;
    std::vector<CallEdge> calls;
    bool accepting = false;
};

struct Grammar {
    std::vector<Node> nodes;
    NodeId entry;
};

std::shared_ptr<const Grammar> json_grammar();
std::shared_ptr<const Grammar> issue_grammar();

} // namespace xgrammar_issue
