// Bundle-scoped pg transport selection. No vendor file or global navigator is modified.
// pg's automatic CloudflareSocket path is NOT used: it doesn't expose node:tls
// authorization/identity observations. If node:tls lacks these, this probe FAILS CLOSED.
const { Socket } = require('node:net');
const { connect } = require('node:tls');
exports.getStream = () => new Socket();
exports.getSecureStream = options => connect(options);
