#ifndef WEBEEBLOCKS_DOCUMENT_SESSION_H
#define WEBEEBLOCKS_DOCUMENT_SESSION_H

#include <string>
#include <string_view>

// One ordinary classroom document per native controller incarnation. WWI
// broadcasts replies and supplies no source socket identity. This is a
// correlation/admission boundary for trusted clients, not authentication.
namespace wbb_document {
constexpr std::string_view prefix = "WEBEEBLOCKS_DOCUMENT_V1 ";
constexpr std::string_view startup = "WEBEEBLOCKS_RUNTIME_V2 READY";
constexpr const char *hello = "WEBEEBLOCKS_RUNTIME_V2 HELLO";

struct Inbound {
  const char *payload = nullptr;
  std::string refusal;
};

class Session {
  std::string owner;

  static bool valid(std::string_view token) {
    if (token.size() != 64) return false;
    for (char c : token)
      if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))) return false;
    return true;
  }

public:
  Inbound receive(const char *raw) {
    if (!raw) return {};
    std::string_view input(raw);
    if (input.substr(0, prefix.size()) != prefix) return {};
    input.remove_prefix(prefix.size());
    if (input.substr(0, 6) == "CLAIM ") {
      const auto token = input.substr(6);
      if (!valid(token)) return {};
      if (owner.empty()) owner.assign(token);
      if (owner == token) return {hello, {}};
      return {nullptr, std::string(prefix) + "REFUSED " + std::string(token)};
    }
    if (input.substr(0, 5) != "DATA ") return {};
    input.remove_prefix(5);
    if (input.size() <= 65 || input[64] != ' ' || owner.empty() ||
        input.substr(0, 64) != owner) return {};
    return {input.data() + 65, {}};
  }

  std::string frame(std::string_view payload) const {
    if (owner.empty() || payload == startup) return std::string(payload);
    return std::string(prefix) + "DATA " + owner + " " + std::string(payload);
  }
};

// Shared by the ordinary owned batch and the frozen PAUSE batch. Never reset
// on activity RESET, disconnect, clock subscription or a refusal. Only the
// lifetime of the controller process establishes a new instance.
inline Session session;
}  // namespace wbb_document
#endif
