"""Audit displayed connectivity without inventing edges or sampling points."""


def audit(graph):
    nodes={n['node_id'] for n in graph.get('nodes',[])}
    confirmed=[e for e in graph.get('edges',[]) if e.get('accepted',True) and e.get('status') in ('validated','manual_confirmed')]
    pending=graph.get('pending',[])
    display_bridges=graph.get('display_bridges',[])
    def components(edges):
        parent={n:n for n in nodes}
        def root(n):
            while parent[n]!=n:parent[n]=parent[parent[n]];n=parent[n]
            return n
        for e in edges:
            a,b=e.get('from_node'),e.get('to_node')
            if a in parent and b in parent:parent[root(a)]=root(b)
        return len({root(n) for n in parent})
    only=components(confirmed);display=components(confirmed+pending+display_bridges)
    return dict(node_count=len(nodes),validated_connection_count=len(confirmed),pending_connection_count=len(pending),
                validated_component_count=only,display_component_count=display,display_connected=bool(nodes) and display==1,
                all_connections_validated=bool(nodes) and only==1 and not pending,
                display_bridge_count=len(display_bridges),added_connections=graph.get('connection_repair',{}).get('repaired_count',0),added_sampling_points=graph.get('sampling_summary',{}).get('added_point_count',0),pending_line_style='solid_red',
                note='实线连通显示包含红色待确认区段与短缺口显示桥；显示桥不进入已验证拓扑或地质解释。有原图证据的恢复连接另见connection_repair_audit.json；本连通性核查不增加或移动点，密度调整另见directional_sampling_audit.json。')
