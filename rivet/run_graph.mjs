import { readFile, writeFile } from 'node:fs/promises';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { runGraphInFile } from '@ironclad/rivet-node';

const PROJECT = join(dirname(fileURLToPath(import.meta.url)), 'xp_letter.rivet-project');

const [graph, inputsPath, outputsPath] = process.argv.slice(2);
if (!graph || !inputsPath || !outputsPath) {
  console.error('Usage: node rivet/run_graph.mjs <graph> <inputs.json> <outputs.json>');
  process.exit(2);
}
if (!process.env.OPENAI_API_KEY) {
  console.error('OPENAI_API_KEY is not set. Export it, or run the pipeline with --no-llm.');
  process.exit(2);
}

try {
  const inputs = JSON.parse(await readFile(inputsPath, 'utf8'));
  const outputs = await runGraphInFile(PROJECT, {
    graph,
    inputs,
    openAiKey: process.env.OPENAI_API_KEY,
  });
  const values = Object.fromEntries(
    Object.entries(outputs).map(([name, output]) => [name, output?.value]),
  );
  await writeFile(outputsPath, JSON.stringify(values), 'utf8');
  process.exit(0);
} catch (error) {
  console.error(`Graph ${graph} failed: ${error.message}`);
  process.exit(1);
}
