//! Python Memory Guardian - Rust language server (tower-lsp + tree-sitter).
//!
//! Mirrors src/python/memory_guardian/rules/ rule-for-rule, module for module. Message text comes
//! from the shared src/python/memory_guardian/messages.json (embedded at compile time), and
//! interpreter facts come from probe.py in that folder, run by the VS Code client against the user's
//! configured interpreter and passed in initializationOptions.profile.
mod analyze;
mod fstring;
mod index;
mod list_once;
mod lsp;
mod messages;
mod module_growth;
mod policy;
mod positions;
mod sql;
mod syntax;
mod tables;
mod threads;
mod visitor;

use tower_lsp::{LspService, Server};

use crate::lsp::Backend;

/// The stack of every thread that can run an analysis. An analysis recurses once per level of the
/// syntax tree, up to analyze::MAX_DEPTH levels, at a few kilobytes per level. The default stack is
/// 1 MB for the main thread on Windows, 8 MB on Linux and macOS and 2 MB for a tokio worker; one fixed
/// size makes the limit the same on each of them, with room to spare.
const STACK_BYTES: usize = 16 << 20;

async fn serve() {
    let (service, socket) = LspService::new(|client| Backend {
        client, docs: Default::default(), facts: Default::default(), policies: Default::default(),
    });
    Server::new(tokio::io::stdin(), tokio::io::stdout(), socket).serve(service).await;
}

fn main() -> std::io::Result<()> {
    // The server future runs on the thread that calls block_on, and a debounced analysis on a worker.
    let server = std::thread::Builder::new().name("server".into()).stack_size(STACK_BYTES).spawn(|| {
        let runtime = tokio::runtime::Builder::new_multi_thread().enable_all().thread_stack_size(STACK_BYTES).build()?;
        runtime.block_on(serve());
        Ok::<(), std::io::Error>(())
    })?;
    server.join().unwrap_or_else(|_| Err(std::io::Error::other("the server thread stopped")))
}
