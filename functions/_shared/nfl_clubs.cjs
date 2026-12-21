// Pages' Wrangler 3 parser rejects JSON import attributes, while Node ESM
// requires them. Both can load the same club data as the Python publisher this way.
module.exports = require('./nfl_clubs.json');
