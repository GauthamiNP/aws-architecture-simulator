import { Archive, Database, Globe, Network, Server, Split, SquareDashed, Undo2, Waypoints } from "lucide-react";
import type { NodeType } from "./types";

export const ICONS: Record<NodeType, typeof Server> = {
  internet: Globe, vpc: Network, subnet: SquareDashed, nat: Waypoints, alb: Split, ec2: Server, rds: Database, s3: Archive,
};
export const UndoIcon = () => <Undo2 size={17} aria-hidden />;
