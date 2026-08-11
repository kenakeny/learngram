import { fetchGraph } from "@/lib/api";
import { GraphView } from "@/components/graph-view";

export default async function GraphPage() {
  try {
    const { nodes, edges } = await fetchGraph();
    return <GraphView nodes={nodes} edges={edges} />;
  } catch {
    return <GraphView nodes={[]} edges={[]} apiError />;
  }
}
