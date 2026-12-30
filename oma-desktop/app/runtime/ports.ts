/**
 * The local ports, chosen once and then kept. Sign-ins of connected tools and AI clients (`/mcp`) are saved with the
 * Console's address, so a new port on every launch would break them.
 */
import { createServer } from "node:net";
import { readJson, writePrivateFile } from "./files.ts";

export const portNames = ["console", "gateway", "workspace", "kanban"] as const;
export type PortName = typeof portNames[number];
export type Ports = Record<PortName, number>;

/**
 * Not the Docker install's ports, so both can run on one computer. All are below 32768, where Linux starts to hand out
 * ports for outgoing connections.
 */
const preferred: Ports = { console: 23000, gateway: 28642, workspace: 28643, kanban: 29119 };
const step = 10;

function canListen(port: number, host: string): Promise<boolean> {
  return new Promise((resolve) => {
    const server = createServer();
    server.once("error", (error: NodeJS.ErrnoException) => resolve(error.code !== "EADDRINUSE" && error.code !== "EACCES"));
    server.listen({ port, host, exclusive: true }, () => server.close(() => resolve(true)));
  });
}

/** Both loopback addresses: the Console opens as `localhost`, which browsers try over IPv6 first. */
export async function portIsFree(port: number): Promise<boolean> {
  return await canListen(port, "127.0.0.1") && await canListen(port, "::1");
}

const validPort = (value: unknown): value is number => Number.isInteger(value) && Number(value) >= 1024 && Number(value) <= 65535;

export async function choosePorts(file: string, isFree: (port: number) => Promise<boolean> = portIsFree): Promise<Ports> {
  const read = readJson(file);
  const saved = (typeof read === "object" && read !== null ? read : {}) as Partial<Record<PortName, unknown>>;
  const chosen: Partial<Ports> = {};
  const taken = new Set<number>();
  for (const name of portNames) {
    const known = saved[name];
    let port = validPort(known) ? known : preferred[name];
    while (taken.has(port) || !(await isFree(port))) {
      port += step;
      if (port > 65535) throw new Error(`No free local port was found for ${name}.`);
    }
    taken.add(port);
    chosen[name] = port;
  }
  const ports = chosen as Ports;
  if (portNames.some((name) => saved[name] !== ports[name])) writePrivateFile(file, `${JSON.stringify(ports, null, 2)}\n`);
  return ports;
}
