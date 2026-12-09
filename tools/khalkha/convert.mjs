import { readFileSync } from 'node:fs';
import { analyze } from '@gege-mn/gege-converter';

const text = readFileSync(0, 'utf8');
let unresolved = 0;
let ambiguous = 0;
const output = analyze(text).map(({ token, candidates }) => {
    if (token.kind !== 'word') {
        return token.text;
    }
    const selected = candidates[0];
    if (!selected || selected.provenance === 'guess') {
        unresolved += 1;
        return token.text;
    }
    if (candidates.some(({ script, provenance, confidence }) =>
        script !== selected.script && provenance !== 'guess' && confidence >= selected.confidence * 0.9)) {
        ambiguous += 1;
    }
    return selected.script;
}).join('');
process.stdout.write(JSON.stringify({ text: output, unresolved, ambiguous }));
