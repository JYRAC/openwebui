CREATE TABLE users(email TEXT PRIMARY KEY);
CREATE TABLE user_groups(email TEXT, group_email TEXT, PRIMARY KEY(email, group_email));
CREATE TABLE documents(id TEXT PRIMARY KEY, name TEXT, link TEXT);
CREATE TABLE document_acl(document_id TEXT, principal TEXT, PRIMARY KEY(principal, document_id));
CREATE TABLE chunks(id INTEGER PRIMARY KEY, document_id TEXT, content TEXT, embedding BLOB);
CREATE INDEX chunks_doc ON chunks(document_id);
CREATE VIRTUAL TABLE fts USING fts5(tokens);
