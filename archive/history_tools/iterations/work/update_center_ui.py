from pathlib import Path
root=Path(__file__).resolve().parents[1];engine=root/'outputs/sediment_bottom_app/engine'
p=engine/'validated_review.html';s=p.read_text(encoding='utf-8')
def replace(old,new):
    global s
    assert s.count(old)==1,(old[:70],s.count(old));s=s.replace(old,new)
replace("function nodeMap()", "function reviewReasons(n){const reasons=(n.review_reasons||[]).filter(r=>r!=='connection_unconfirmed'&&r!=='point_moved');if(pendingEdges().some(e=>e.from_node===n.node_id||e.to_node===n.node_id))reasons.unshift('connection_unconfirmed');if(n.manual_modified)reasons.push('point_moved');return [...new Set(reasons)]}\nfunction reviewText(n){return reviewReasons(n).map(r=>(graph.review_reason_labels||{})[r]||r).join('；')}\nfunction nodeMap()")
replace(' · ${n.point_kind}`',' · ${n.point_kind}${reviewText(n)?" · 待核对："+reviewText(n):""}`')
replace('rows.push({...n,...sourceCoordinates(n),needs_review:', 'rows.push({...n,...sourceCoordinates(n),review_reasons:reviewReasons(n),needs_review:')
replace("if(n.needs_review)notes+=' 本点位于待核对区域或未确认连接附近。';", "if(n.needs_review)notes+=' 本点位于待核对区域或未确认连接附近。';if(n.review_reasons?.length)notes+=' 待核对原因：'+n.review_reasons.map(r=>(graph.review_reason_labels||{})[r]||r).join('；')+'。';")
replace('细线清理可能改变小尺度细节。', '取线条中心；断层处分别延伸两侧正常底界，依据不足时保留并提示。红圈表示需核对，不等于点一定错误。将鼠标移近点可查看具体原因。')
p.write_text(s,encoding='utf-8')
p=root/'outputs/sediment_bottom_app/index.html';s=p.read_text(encoding='utf-8')
replace(' / y ${(+nearest.pixel_y).toFixed(1)} px`', ' / y ${(+nearest.pixel_y).toFixed(1)} px${nearest.review_reasons?.length?" · 待核对："+nearest.review_reasons.map(r=>loadedGraph?.review_reason_labels?.[r]||r).join("；"):""}`')
p.write_text(s,encoding='utf-8');print('Updated review reason readouts and CSV notes.')
