from pathlib import Path
root=Path(__file__).resolve().parents[1];app=root/'outputs/sediment_bottom_app'
path=app/'index.html';text=path.read_text(encoding='utf-8')
old="await loadImage(url);$('right').value=sourceImage.width-1;$('bottom').value=sourceImage.height-1;paint();status('图像已加载'"
new="await loadImage(url);resetImageBounds();status('图像已加载'"
assert old in text;text=text.replace(old,new)
# Changing calibration invalidates the previous physical-unit assumption.
text=text.replace("function resetImageBounds(){ $('left').value=0;", "function resetImageBounds(){ $('origin').value=0;$('scale1').value=0;$('scale2').value=100;$('scaleKm').value=10;$('depthY1').value=0;$('depthZ1').value=0;$('depthY2').value=100;$('depthZ2').value=10;$('left').value=0;")
path.write_text(text,encoding='utf-8')
path=app/'engine/validated_review.html';text=path.read_text(encoding='utf-8')
anchor='function records(){'
helper="function sourceCoordinates(n){const p=graph.image_provenance||{},origin=p.crop_origin_px||[0,0],x=n.pixel_x+origin[0],y=n.pixel_y+origin[1];return {source_pixel_x:x,source_pixel_y:y,...(p.render_dpi?{rendered_page_x_pt:x*72/p.render_dpi,rendered_page_y_pt:y*72/p.render_dpi,pdf_page:p.pdf_page}:{})}}\n"
assert anchor in text;text=text.replace(anchor,helper+anchor)
text=text.replace('rows.push({...n,needs_review:', 'rows.push({...n,...sourceCoordinates(n),needs_review:')
text=text.replace("'source_pixel_y','relative_x_px'", "'source_pixel_y','rendered_page_x_pt','rendered_page_y_pt','pdf_page','relative_x_px'")
path.write_text(text,encoding='utf-8')
(root/'work/app_ui_check.js').write_text((app/'index.html').read_text(encoding='utf-8').split('<script>',1)[1].split('</script>',1)[0],encoding='utf-8')
print('Cleared stale calibration on new crop; review exports recalculate source-page coordinates.')
