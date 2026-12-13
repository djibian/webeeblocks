#ifndef WEBEEBLOCKS_DOCUMENT_SESSION_H
#define WEBEEBLOCKS_DOCUMENT_SESSION_H
#include <string>
#include <string_view>

// Exclusive classroom document per native process. The two tokens correlate
// broadcasts and reject old claims; they are not authentication credentials.
namespace wbb_document {
constexpr std::string_view prefix = "WEBEEBLOCKS_DOCUMENT_V1 ";
constexpr std::string_view startup = "WEBEEBLOCKS_RUNTIME_V2 READY";
constexpr const char *hello = "WEBEEBLOCKS_RUNTIME_V2 HELLO";
std::string freshEpoch();  // Independent of the private evaluator epoch.

struct Inbound {
  const char *payload = nullptr;
  std::string reply;
};
class Session {
  std::string epoch, owner;
  static bool valid(std::string_view token, std::size_t length) {
    return token.size() == length &&
      token.find_first_not_of("0123456789abcdef") == token.npos;
  }
  std::string frameFor(std::string_view kind, std::string_view doc) const {
    return std::string(prefix) + std::string(kind) + " " + epoch + " " + std::string(doc);
  }
public:
  Inbound receive(const char *raw, std::string (*generate)() = freshEpoch) {
    if (!raw) return {};
    std::string_view input(raw);
    if (input.substr(0, prefix.size()) != prefix ||
        input.find_first_of("\r\n") != input.npos) return {};
    input.remove_prefix(prefix.size());
    if (input.substr(0, 9) == "DISCOVER ") {
      const auto doc = input.substr(9);
      if (!valid(doc, 64)) return {};
      if (epoch.empty()) {
        auto fresh = generate();
        if (!valid(fresh, 32)) return {};
        epoch = fresh;
      }
      return {nullptr, frameFor(owner.empty() || owner == doc ? "CHALLENGE" : "REFUSED", doc)};
    }
    const bool claim = input.substr(0, 6) == "CLAIM ";
    if (!claim && input.substr(0, 5) != "DATA ") return {};
    input.remove_prefix(claim ? 6 : 5);
    if (epoch.empty() || input.size() < 97 || input[32] != ' ' ||
        input.substr(0, 32) != epoch) return {};
    const auto doc = input.substr(33, 64);
    if (!valid(doc, 64)) return {};
    if (claim) {
      if (input.size() != 97) return {};
      if (owner.empty()) owner.assign(doc);
      // The normal native broker, not admission, answers the real HELLO.
      if (owner == doc) return {hello, {}};
      return {nullptr, frameFor("REFUSED", doc)};
    }
    if (input.size() <= 98 || input[97] != ' ' || owner != doc) return {};
    return {input.data() + 98, {}};
  }
  std::string frame(std::string_view payload) const {
    if (payload == startup) return std::string(payload);
    if (owner.empty() || payload.empty() || payload.find_first_of("\r\n") != payload.npos) return {};
    return frameFor("DATA", owner) + " " + std::string(payload);
  }
};

// Both receive paths share this state. RESET and disconnect never reassign
// it; a different native process must generate its own independent epoch.
inline Session session;
}  // namespace wbb_document
#endif
