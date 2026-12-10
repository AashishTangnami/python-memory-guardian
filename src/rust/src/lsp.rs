//! LSP wiring: document state, debounced publishing and the tower-lsp backend.
use std::collections::HashMap;
use std::sync::Arc;
use std::time::Duration;

use serde_json::Value;
use tokio::sync::{Mutex, RwLock};
use tower_lsp::jsonrpc::Result;
use tower_lsp::lsp_types::*;
use tower_lsp::{Client, LanguageServer};

use crate::analyze::*;
use crate::messages::*;
use crate::policy::Policies;

const DEBOUNCE: Duration = Duration::from_millis(350);

// ---------------------------------------------------------------- LSP wiring
pub(crate) type Docs = Arc<Mutex<HashMap<Url, (i32, String)>>>;

pub(crate) struct Backend {
    pub(crate) client: Client,
    pub(crate) docs: Docs,
    pub(crate) facts: Arc<RwLock<Facts>>,
    pub(crate) policies: Arc<RwLock<Policies>>,
}

/// What an analysis reads besides the document: interpreter facts and the project policies.
#[derive(Clone)]
struct Session {
    facts: Arc<RwLock<Facts>>,
    policies: Arc<RwLock<Policies>>,
}

impl Backend {
    fn session(&self) -> Session {
        Session { facts: self.facts.clone(), policies: self.policies.clone() }
    }
}

async fn publish(client: &Client, docs: &Docs, session: &Session, uri: Url, expected: Option<i32>) {
    let Some((version, text)) = docs.lock().await.get(&uri).cloned() else { return };
    if expected.is_some_and(|v| v != version) {
        return; // superseded by a newer edit
    }
    let facts = session.facts.read().await.clone();
    let policy = session.policies.read().await.select(uri.as_str());
    if let Some(d) = analyze(&text, &uri, &facts, &policy) {
        client.publish_diagnostics(uri, d, Some(version)).await;
    }
}

#[tower_lsp::async_trait]
impl LanguageServer for Backend {
    async fn initialize(&self, p: InitializeParams) -> Result<InitializeResult> {
        // initializationOptions.policies = the workspace's .memory-guardian.json files; a policy never
        // stops the server, and `initialized` reports the entries that were left out.
        *self.policies.write().await = Policies::from_options(p.initialization_options.as_ref());
        // initializationOptions.profile = probe.py output; anything missing -> neutral text.
        if let Some(Value::Object(profile)) = p.initialization_options.as_ref().and_then(|o| o.get("profile")) {
            let mut f = self.facts.write().await;
            for (k, v) in profile {
                match v {
                    Value::String(s) => { f.insert(k.clone(), s.clone()); }
                    Value::Number(n) => { f.insert(k.clone(), n.to_string()); }
                    _ => {}
                }
            }
        }
        Ok(InitializeResult {
            capabilities: ServerCapabilities {
                text_document_sync: Some(TextDocumentSyncCapability::Options(TextDocumentSyncOptions {
                    open_close: Some(true),
                    change: Some(TextDocumentSyncKind::FULL),
                    save: Some(TextDocumentSyncSaveOptions::Supported(true)),
                    ..Default::default()
                })),
                ..Default::default()
            },
            server_info: Some(ServerInfo { name: "python-memory-guardian".into(), version: Some(env!("CARGO_PKG_VERSION").into()) }),
        })
    }

    async fn initialized(&self, _: InitializedParams) {
        let notices = self.policies.read().await.notices();
        for notice in notices {
            self.client.show_message(MessageType::WARNING, notice).await;
        }
    }

    async fn shutdown(&self) -> Result<()> {
        Ok(())
    }

    async fn did_open(&self, p: DidOpenTextDocumentParams) {
        let d = p.text_document;
        self.docs.lock().await.insert(d.uri.clone(), (d.version, d.text));
        publish(&self.client, &self.docs, &self.session(), d.uri, None).await;
    }

    async fn did_change(&self, p: DidChangeTextDocumentParams) {
        let Some(change) = p.content_changes.into_iter().last() else { return };
        let (uri, version) = (p.text_document.uri, p.text_document.version);
        self.docs.lock().await.insert(uri.clone(), (version, change.text));
        let (client, docs, session) = (self.client.clone(), self.docs.clone(), self.session());
        tokio::spawn(async move {
            tokio::time::sleep(DEBOUNCE).await;
            publish(&client, &docs, &session, uri, Some(version)).await;
        });
    }

    async fn did_save(&self, p: DidSaveTextDocumentParams) {
        publish(&self.client, &self.docs, &self.session(), p.text_document.uri, None).await;
    }

    async fn did_close(&self, p: DidCloseTextDocumentParams) {
        self.docs.lock().await.remove(&p.text_document.uri);
        self.client.publish_diagnostics(p.text_document.uri, vec![], None).await;
    }
}
