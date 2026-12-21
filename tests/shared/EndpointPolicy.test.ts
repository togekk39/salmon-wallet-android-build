import { describe, it, expect } from "vitest";
import {
  endpoints,
  genesis,
  initialPolicy,
  parseEnvelope,
  validatePolicy,
  type Endpoint,
  type Chain,
  type Policy,
} from "./endpoints";
import { offline } from "./offline.test-utils";
offline();

const sol = "solana-mainnet";
const http = "https://rpc.example.invalid/api";
const ws = "wss://rpc.example.invalid/socket";
function config(nodes: Endpoint[], network: Chain = sol): Policy {
  return { ...initialPolicy(), customOnly: true, nodes: { [network]: nodes } };
}
describe("reject unsafe endpoints without changing a saved node", () => {
  it.each([
    "http://rpc.example.invalid",
    "wss://rpc.example.invalid",
    "https://user@example.invalid",
    "https://example.invalid/#fragment",
    "https://SalmonWallet.io./api",
    "https://API.salmonwallet.io",
    "https://te4x28v8e0.execute-api.us-east-1.amazonaws.com",
    "https://vdlgzf8qjd.execute-api.us-east-1.amazonaws.com",
    "https://d1fh2pwo7kzely.cloudfront.net",
    http + " ".repeat(2),
    http + "/".repeat(1024),
  ])("refuses %s before writing any value", async (target) => {
    await endpoints.save(config([{ http, ws }]));
    const signal = endpoints.signal;
    const revision = endpoints.version();
    await expect(endpoints.save(config([{ http: target }]))).rejects.toThrow();
    expect(endpoints.version()).toBe(revision);
    expect(signal.aborted).toBe(false);
    expect(endpoints.list(sol)).toEqual([{ http, ws }]);
  });
  it("canonicalizes duplicates, limits node count and refuses foreign WS routes", () => {
    expect(() =>
      validatePolicy(
        config([{ http }, { http: "https://RPC.EXAMPLE.INVALID:443/api" }]),
      ),
    ).toThrow("Duplicate");
    expect(() =>
      validatePolicy(
        config(Array.from({ length: 9 }, (_, i) => ({ http: http + i }))),
      ),
    ).toThrow("Invalid chain");
    expect(() =>
      validatePolicy(config([{ http, ws: "wss://other.invalid" }])),
    ).toThrow("host mismatch");
    expect(() =>
      validatePolicy(config([{ http, ws: "ws://rpc.example.invalid" }])),
    ).toThrow("Invalid endpoint");
  });
  it("Esplora endpoints cannot take WSS or query state", () => {
    expect(() =>
      validatePolicy(config([{ http, ws }], "bitcoin-testnet")),
    ).toThrow("Esplora");
    expect(() =>
      validatePolicy(config([{ http: http + "?query=1" }], "bitcoin-mainnet")),
    ).toThrow("Esplora");
  });
  it("requires valid genesis and a single isolated cluster for every local Solana fallback", () => {
    const local = "https://127.0.0.1:8400";
    const first = "11111111111111111111111111111111";
    const second = "So11111111111111111111111111111111111111112";
    const valid = { http: local, genesisHash: first };
    expect(() =>
      validatePolicy(config([valid], "solana-localnet")),
    ).not.toThrow();
    expect(() => validatePolicy(config([valid]))).toThrow("identity is fixed");
    expect(() =>
      validatePolicy(config([{ http: local }], "solana-localnet")),
    ).toThrow("Pin");
    expect(() =>
      validatePolicy(config([{ http, genesisHash: first }], "solana-localnet")),
    ).toThrow("loopback");
    expect(() =>
      validatePolicy(
        config([{ http: local, genesisHash: genesis[sol] }], "solana-localnet"),
      ),
    ).toThrow("Pin");
    expect(() =>
      validatePolicy(
        config(
          [valid, { http: local + "/next", genesisHash: second }],
          "solana-localnet",
        ),
      ),
    ).toThrow("same cluster");
  });
  it("changing the primary cancels pending work and limits the routing list", async () => {
    const nodes = [{ http, ws }, { http: http + "/next" }];
    await endpoints.save(config(nodes));
    const old = endpoints.signal;
    expect(endpoints.list(sol)).toEqual(nodes);
    await endpoints.save({ ...config(nodes), failover: false });
    expect(old.aborted).toBe(true);
    expect(endpoints.list(sol)).toEqual([nodes[0]]);
    expect(endpoints.list("solana-testnet")).toEqual([]);
    expect(endpoints.optional).toBeNull();
  });
});

describe("RPC response validation before wallet use", () => {
  it("keeps lossless integer values", () => {
    expect(
      parseEnvelope(
        '{"jsonrpc":"2.0","id":12,"result":18446744073709551615}',
        12,
      ).result,
    ).toEqual(18446744073709551615n);
  });
  it.each([
    "null",
    "{}",
    '{"jsonrpc":"2.0","id":1,"result":0}',
    '{"jsonrpc":"1.0","id":2,"result":0}',
    '{"jsonrpc":"2.0","id":2}',
    '{"jsonrpc":"2.0","id":2,"result":0,"error":null}',
    '{"jsonrpc":"2.0","id":2,"error":{"code":"429","message":"limited"}}',
    '{"jsonrpc":"2.0","id":2,"error":null}',
  ])("refuses an invalid envelope %s", (body) => {
    expect(() => parseEnvelope(body, 2)).toThrow("RPC invalid");
  });
  it.each([429, -32005, -32603])(
    "recognizes unavailable provider reply %s",
    (code) => {
      const body = JSON.stringify({
        jsonrpc: "2.0",
        id: 2,
        error: { code, message: "node error" },
      });
      expect(() => parseEnvelope(body, 2)).toThrow(
        code === 429 ? "RPC rate" : "RPC offline",
      );
    },
  );
});
