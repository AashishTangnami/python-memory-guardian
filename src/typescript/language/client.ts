/** Start, restart and stop the language client. Restarts are serialized through one lifecycle promise. */
import * as vscode from "vscode";
import { LanguageClient, LanguageClientOptions } from "vscode-languageclient/node";
import { readPolicies } from "./policy";
import { probeInterpreter } from "./probe";
import { serverOptions } from "./serverOptions";

type Adjust = (uri: vscode.Uri, diagnostics: vscode.Diagnostic[]) => vscode.Diagnostic[];

let client: LanguageClient | undefined;
let output: vscode.OutputChannel | undefined;
let adjust: Adjust | undefined;
let lifecycle: Promise<void> = Promise.resolve();
/** A restart that is queued and has not started. Further requests share it instead of adding more. */
let queued: Promise<void> | undefined;
let shuttingDown = false;

/** Prepare for a new activation. `adjustDiagnostics` passes static findings through the runtime profile. */
export function prepareClient(channel: vscode.OutputChannel, adjustDiagnostics: Adjust): void {
  shuttingDown = false;
  output = channel;
  adjust = adjustDiagnostics;
}

/** The running client's diagnostic collection, if one is running. */
export function clientDiagnostics(): vscode.DiagnosticCollection | undefined {
  return client?.diagnostics;
}

async function startClient(ctx: vscode.ExtensionContext): Promise<void> {
  // The probe starts first; the policy files are read while it runs.
  const [profile, policies] = await Promise.all([probeInterpreter(ctx, output), readPolicies(output)]);
  const clientOptions: LanguageClientOptions = {
    documentSelector: [
      { scheme: "file", language: "python" },
      { scheme: "untitled", language: "python" },
    ],
    diagnosticCollectionName: "python-memory-guardian",
    // profile: the interpreter facts. policies: the text of every .memory-guardian.json with its
    // folder URI; the server validates them and applies the nearest one to each document.
    initializationOptions: { profile, policies },
    outputChannel: output,
    // Static findings pass through the runtime profile: hot lines are raised one
    // severity level with measured evidence, cold lines are lowered to hints.
    middleware: {
      handleDiagnostics: (uri, diagnostics, next) =>
        next(uri, adjust ? adjust(uri, diagnostics) : diagnostics),
    },
  };
  try {
    client = new LanguageClient(
      "pythonMemoryGuardian",
      "Python Memory Guardian",
      serverOptions(ctx),
      clientOptions,
    );
    await client.start();
  } catch (err) {
    client = undefined;
    vscode.window.showErrorMessage(`Python Memory Guardian failed to start: ${err}`);
  }
}

/**
 * Stop the running server and start a new one. Restarts run one after another. A request made while
 * one is already waiting returns that one: it has not read the settings and policy files yet, so it
 * covers the new request too. A request made while a restart runs queues exactly one more.
 */
export function restartClient(ctx: vscode.ExtensionContext): Promise<void> {
  if (queued) return queued;
  const restart = lifecycle.catch(err => output?.appendLine(`Server stop failed: ${err}`)).then(async () => {
    queued = undefined;
    if (shuttingDown) return;
    await client?.stop();
    client = undefined;
    await startClient(ctx);
  });
  queued = lifecycle = restart;
  return restart;
}

export function stopClient(): Thenable<void> {
  shuttingDown = true;
  return lifecycle.catch(() => {}).then(async () => {
    await client?.stop();
    client = undefined;
  });
}
