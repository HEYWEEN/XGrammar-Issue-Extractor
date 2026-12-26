#include "grammar.hpp"

#include <utility>

namespace xgrammar_issue {
namespace {

class RuleGraph {
public:
    NodeId node(bool accepting = false) {
        nodes_.push_back(Node{{}, {}, accepting});
        return nodes_.size() - 1;
    }

    void range(NodeId from, NodeId to, Byte first, Byte last) {
        std::bitset<256> chars;
        for (unsigned int value = first; value <= last; ++value) {
            chars.set(value);
        }
        nodes_[from].bytes.push_back(ByteEdge{chars, to});
    }

    void bytes(NodeId from, NodeId to, std::string_view values) {
        std::bitset<256> chars;
        for (char value : values) {
            chars.set(static_cast<Byte>(value));
        }
        nodes_[from].bytes.push_back(ByteEdge{chars, to});
    }

    void literal(NodeId from, NodeId to, std::string_view text) {
        for (std::size_t i = 0; i < text.size(); ++i) {
            const NodeId next = i + 1 == text.size() ? to : node();
            bytes(from, next, text.substr(i, 1));
            from = next;
        }
    }

    void whitespace(NodeId at) {
        bytes(at, at, " \t\r\n");
    }

    void call(NodeId from, NodeId entry, NodeId resume) {
        nodes_[from].calls.push_back(CallEdge{entry, resume});
    }

    Grammar finish(NodeId entry) && {
        return Grammar{std::move(nodes_), entry};
    }

private:
    std::vector<Node> nodes_;
};

NodeId add_string(RuleGraph& graph) {
    const NodeId entry = graph.node();
    const NodeId body = graph.node();
    const NodeId escape = graph.node();
    const NodeId done = graph.node(true);
    graph.bytes(entry, body, "\"");
    graph.bytes(body, done, "\"");
    graph.bytes(body, escape, "\\");
    graph.range(body, body, 0x20, 0x21);
    graph.range(body, body, 0x23, 0x5b);
    graph.range(body, body, 0x5d, 0x7f);
    graph.bytes(escape, body, "\"\\/bfnrt");

    NodeId hex = graph.node();
    graph.bytes(escape, hex, "u");
    for (int i = 0; i < 4; ++i) {
        const NodeId next = i == 3 ? body : graph.node();
        graph.range(hex, next, '0', '9');
        graph.range(hex, next, 'a', 'f');
        graph.range(hex, next, 'A', 'F');
        hex = next;
    }

    // The first continuation byte of some UTF-8 sequences is restricted.
    // This keeps overlong encodings, surrogates and out-of-range code points out.
    const NodeId remaining_one = graph.node();
    const NodeId remaining_two = graph.node();
    const NodeId remaining_three = graph.node();
    graph.range(remaining_one, body, 0x80, 0xbf);
    graph.range(remaining_two, remaining_one, 0x80, 0xbf);
    graph.range(remaining_three, remaining_two, 0x80, 0xbf);
    graph.range(body, remaining_one, 0xc2, 0xdf);
    graph.range(body, remaining_two, 0xe1, 0xec);
    graph.range(body, remaining_two, 0xee, 0xef);
    graph.range(body, remaining_three, 0xf1, 0xf3);
    struct Utf8Constraint {
        Byte lead;
        Byte first_min;
        Byte first_max;
    };
    static constexpr Utf8Constraint constraints[] = {
        {0xe0, 0xa0, 0xbf},
        {0xed, 0x80, 0x9f},
        {0xf0, 0x90, 0xbf},
        {0xf4, 0x80, 0x8f},
    };
    for (const auto& rule : constraints) {
        const NodeId first_continuation = graph.node();
        const NodeId next = rule.lead < 0xf0 ? remaining_one : remaining_two;
        graph.range(body, first_continuation, rule.lead, rule.lead);
        graph.range(first_continuation, next, rule.first_min, rule.first_max);
    }
    return entry;
}

NodeId add_number(RuleGraph& graph) {
    const NodeId entry = graph.node();
    const NodeId signed_integer = graph.node();
    const NodeId zero = graph.node(true);
    const NodeId integer = graph.node(true);
    const NodeId dot = graph.node();
    const NodeId fraction = graph.node(true);
    const NodeId exponent_marker = graph.node();
    const NodeId exponent_sign = graph.node();
    const NodeId exponent = graph.node(true);

    graph.bytes(entry, signed_integer, "-");
    for (NodeId start : {entry, signed_integer}) {
        graph.bytes(start, zero, "0");
        graph.range(start, integer, '1', '9');
    }
    graph.range(integer, integer, '0', '9');
    for (NodeId whole : {zero, integer}) {
        graph.bytes(whole, dot, ".");
        graph.bytes(whole, exponent_marker, "eE");
    }
    graph.range(dot, fraction, '0', '9');
    graph.range(fraction, fraction, '0', '9');
    graph.bytes(fraction, exponent_marker, "eE");
    graph.bytes(exponent_marker, exponent_sign, "+-");
    graph.range(exponent_marker, exponent, '0', '9');
    graph.range(exponent_sign, exponent, '0', '9');
    graph.range(exponent, exponent, '0', '9');
    return entry;
}

NodeId add_object(RuleGraph& graph, NodeId string, NodeId value) {
    const NodeId entry = graph.node();
    const NodeId first = graph.node();
    const NodeId key = graph.node();
    const NodeId colon = graph.node();
    const NodeId item = graph.node();
    const NodeId after_item = graph.node();
    const NodeId done = graph.node(true);
    graph.bytes(entry, first, "{");
    graph.bytes(first, done, "}");
    graph.call(first, string, colon);
    graph.call(key, string, colon);
    graph.bytes(colon, item, ":");
    graph.call(item, value, after_item);
    graph.bytes(after_item, key, ",");
    graph.bytes(after_item, done, "}");
    for (NodeId point : {first, key, colon, item, after_item}) {
        graph.whitespace(point);
    }
    return entry;
}

NodeId add_array(RuleGraph& graph, NodeId value) {
    const NodeId entry = graph.node();
    const NodeId first = graph.node();
    const NodeId item = graph.node();
    const NodeId after_item = graph.node();
    const NodeId done = graph.node(true);
    graph.bytes(entry, first, "[");
    graph.bytes(first, done, "]");
    graph.call(first, value, after_item);
    graph.call(item, value, after_item);
    graph.bytes(after_item, item, ",");
    graph.bytes(after_item, done, "]");
    for (NodeId point : {first, item, after_item}) {
        graph.whitespace(point);
    }
    return entry;
}

Grammar build_json() {
    RuleGraph graph;
    const NodeId root = graph.node();
    const NodeId trailing = graph.node(true);
    const NodeId value = graph.node();
    const NodeId done = graph.node(true);
    const NodeId string = add_string(graph);

    for (NodeId component :
         {string, add_number(graph), add_object(graph, string, value), add_array(graph, value)}) {
        graph.call(value, component, done);
    }
    for (std::string_view text : {"true", "false", "null"}) {
        const NodeId literal_start = graph.node();
        graph.literal(literal_start, done, text);
        graph.call(value, literal_start, done);
    }
    graph.whitespace(root);
    graph.whitespace(trailing);
    graph.call(root, value, trailing);
    return std::move(graph).finish(root);
}

Grammar build_issue() {
    RuleGraph graph;
    const NodeId root = graph.node();
    const NodeId trailing = graph.node(true);
    const NodeId integer_start = graph.node();
    const NodeId integer = graph.node(true);
    graph.bytes(integer_start, integer, "0");
    const NodeId positive = graph.node(true);
    graph.range(integer_start, positive, '1', '9');
    graph.range(positive, positive, '0', '9');
    const NodeId list = add_array(graph, integer_start);

    graph.whitespace(root);
    graph.whitespace(trailing);
    NodeId current = graph.node();
    graph.bytes(root, current, "{");
    for (std::string_view key :
         {"\"observed_behavior\"", "\"expected_behavior\"", "\"reproduction_steps\""}) {
        const NodeId colon = graph.node();
        const NodeId value = graph.node();
        const NodeId separator = graph.node();
        graph.literal(current, colon, key);
        graph.bytes(colon, value, ":");
        graph.call(value, list, separator);
        for (NodeId point : {current, colon, value, separator}) {
            graph.whitespace(point);
        }
        if (key == "\"reproduction_steps\"") {
            graph.bytes(separator, trailing, "}");
        } else {
            current = graph.node();
            graph.bytes(separator, current, ",");
        }
    }
    return std::move(graph).finish(root);
}

} // namespace

std::shared_ptr<const Grammar> json_grammar() {
    static const auto grammar = std::make_shared<const Grammar>(build_json());
    return grammar;
}

std::shared_ptr<const Grammar> issue_grammar() {
    static const auto grammar = std::make_shared<const Grammar>(build_issue());
    return grammar;
}

} // namespace xgrammar_issue
