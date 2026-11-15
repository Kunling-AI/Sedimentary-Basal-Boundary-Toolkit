from pathlib import Path
p=Path('outputs/sediment_bottom_app/engine/auto_prepare.py');s=p.read_text(encoding='utf-8')
a=s.index('    ink=np.zeros_like(core)\n',s.index('def refine_corners'))
b=s.index('\n\n\ndef prepare(',a)
s=s[:a]+'''    # Classify the narrow uncertain stroke between visible fill and visible
    # background by its local distances to those two labels. This places the
    # boundary near the stroke center and rejects the extension below it.
    # Reclassifying the whole band together avoids disconnected outline fringes.
    reach=2*radius+2
    known_background=(np.max(np.abs(data-background),axis=2)<=max(8.,contrast*.5))&~frame_mask
    eligible=morph(core,reach,'dilate')&~morph(core,reach,'erode')&morph(fill,reach,'dilate')&~ambiguous_mask&~frame_mask
    yy,xx=np.where(eligible);df=np.full(len(yy),np.inf);db=np.full(len(yy),np.inf)
    padded_fill=np.pad(fill,reach);padded_bg=np.pad(known_background,reach)
    offsets=sorted((dx*dx+dy*dy,dy,dx) for dy in range(-reach,reach+1) for dx in range(-reach,reach+1) if dx*dx+dy*dy<=reach*reach)
    for squared,dy,dx in offsets:
        for distance,mask in ((df,padded_fill),(db,padded_bg)):
            unknown=np.flatnonzero(~np.isfinite(distance))
            if len(unknown):
                selected=unknown[mask[yy[unknown]+reach+dy,xx[unknown]+reach+dx]]
                distance[selected]=squared
        if np.isfinite(df).all() and np.isfinite(db).all():break
    old=core[yy,xx];decision=old.copy()
    both=np.isfinite(df)&np.isfinite(db)
    decision[both]=(df[both]<db[both])|((df[both]==db[both])&old[both])
    decision[fill[yy,xx]]=True;decision[known_background[yy,xx]]=False
    refined=core.copy();refined[yy,xx]=decision
    added=refined&~core;removed=core&~refined
    return refined,{'recovered_pixel_count':int(added.sum()),'trimmed_ink_pixel_count':int(removed.sum()),
                    'safe_fill_colors':len(safe),'learned_fill_colors_rgb':safe,'ambiguous_colors':len(ambiguous),
                    'ambiguous_color_details':ambiguous,'maximum_recovery_band_px':reach,
                    'rule':'local nearest visible fill/background labels inside a bounded stroke band; frame ink and same-color ambiguity are not extrapolated'}
'''+s[b:]
s=s.replace('    raw_fill=fill.copy();fill_labels,_=labels(fill)','    fill_labels,_=labels(fill)')
p.write_text(s,encoding='utf-8')
