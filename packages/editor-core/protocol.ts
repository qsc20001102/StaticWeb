export interface Packet {
  v: 1;
  nonce: string;
  seq: number;
  type: string;
  payload: Record<string, unknown>;
}
export function accept(
  m: Packet | unknown,
  nonce: string,
  last: number,
  types: string[],
): m is Packet {
  const x = m as Packet;
  return (
    !!x &&
    x.v === 1 &&
    x.nonce === nonce &&
    Number.isSafeInteger(x.seq) &&
    x.seq > last &&
    types.includes(x.type) &&
    !!x.payload &&
    typeof x.payload === "object" &&
    !Array.isArray(x.payload) &&
    new TextEncoder().encode(JSON.stringify(m)).length <=
      (x.type === "SET_DOCUMENT" ? 1048576 + 1024 : 16384)
  );
}
