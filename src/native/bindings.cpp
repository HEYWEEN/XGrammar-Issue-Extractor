#include <pybind11/pybind11.h>
#include <pybind11/stl.h>

#include <stdexcept>
#include <string>
#include <utility>

#include "matcher.hpp"
#include "token_decoder.hpp"

namespace py = pybind11;
using namespace xgrammar_issue;

namespace {

std::shared_ptr<const Grammar> grammar_by_name(const std::string& name) {
    if (name == "json") {
        return json_grammar();
    }
    if (name == "issue") {
        return issue_grammar();
    }
    throw std::invalid_argument("unknown grammar: " + name);
}

MaskMode mode_by_name(const std::string& name) {
    if (name == "scan") {
        return MaskMode::scan;
    }
    if (name == "fixed") {
        return MaskMode::fixed;
    }
    if (name == "adaptive") {
        return MaskMode::adaptive;
    }
    throw std::invalid_argument("unknown mask mode: " + name);
}

py::bytes packed_bits(const TokenMask& mask) {
    return py::bytes(reinterpret_cast<const char*>(mask.bits.data()), mask.bits.size());
}

CachePolicy policy_by_name(const std::string& name) {
    if (name == "eager") {
        return CachePolicy::eager;
    }
    if (name == "lazy") {
        return CachePolicy::lazy;
    }
    throw std::invalid_argument("unknown cache policy: " + name);
}

std::shared_ptr<CompiledDecoder> make_decoder(const std::string& grammar,
                                              CompiledDecoder::Vocabulary vocabulary,
                                              std::vector<TokenId> stop_tokens,
                                              const std::string& mode, const std::string& policy) {
    py::gil_scoped_release release;
    return std::make_shared<CompiledDecoder>(grammar_by_name(grammar), std::move(vocabulary),
                                             std::move(stop_tokens), mode_by_name(mode),
                                             policy_by_name(policy));
}

} // namespace

PYBIND11_MODULE(_native, module) {
    module.doc() = "Byte-level grammar matching and token-mask cache";
    py::class_<Matcher>(module, "Matcher")
        .def(py::init([](const std::string& grammar) {
                 return Matcher(grammar_by_name(grammar));
             }),
             py::arg("grammar") = "json")
        .def("allows",
             [](const Matcher& matcher, py::bytes bytes) {
                 return matcher.allows(static_cast<std::string>(bytes));
             })
        .def("accept",
             [](Matcher& matcher, py::bytes bytes) {
                 return matcher.accept(static_cast<std::string>(bytes));
             })
        .def_property_readonly("can_end", &Matcher::can_end);

    py::class_<TokenMask>(module, "TokenMask")
        .def_property_readonly("bits", &packed_bits)
        .def_readonly("runtime_checks", &TokenMask::runtime_checks);

    py::class_<CacheStats>(module, "CacheStats")
        .def_readonly("payload_bytes", &CacheStats::payload_bytes)
        .def_readonly("accept_lists", &CacheStats::accept_lists)
        .def_readonly("reject_lists", &CacheStats::reject_lists)
        .def_readonly("bitmaps", &CacheStats::bitmaps)
        .def_readonly("eligible_nodes", &CacheStats::eligible_nodes)
        .def_readonly("build_ns", &CacheStats::build_ns);

    py::class_<DecoderSession>(module, "DecoderSession")
        .def("mask", &DecoderSession::mask)
        .def_property_readonly("active_nodes", &DecoderSession::active_nodes)
        .def("accept", &DecoderSession::accept)
        .def_property_readonly("can_end", &DecoderSession::can_end)
        .def_property_readonly("terminated", &DecoderSession::terminated);

    py::class_<CompiledDecoder, std::shared_ptr<CompiledDecoder>>(module, "CompiledDecoder")
        .def(py::init(&make_decoder), py::arg("grammar"), py::arg("vocabulary"),
             py::arg("stop_tokens"), py::arg("mode") = "adaptive", py::kw_only(),
             py::arg("cache_policy") = "eager")
        .def("prewarm", &CompiledDecoder::prewarm, py::arg("nodes"),
             py::call_guard<py::gil_scoped_release>())
        .def("new_session",
             [](const std::shared_ptr<CompiledDecoder>& decoder) {
                 return DecoderSession(decoder);
             })
        .def_property_readonly("cache_stats", &CompiledDecoder::cache_stats);
}
