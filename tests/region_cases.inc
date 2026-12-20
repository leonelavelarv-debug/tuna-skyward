// Incluido dentro de menuCases con el quad, la textura y el EFB del port.
{
    const auto original=p.items;
    auto& trial=ss_region::trial;
    auto draw=p.items.at(0), copy=p.items.at(1);
    auto base=draw, end=copy;
    base.vp[0]=base.vp[1]=0;
    base.vp[2]=640; base.vp[3]=528;
    base.sc[0]=base.sc[1]=0;
    base.sc[2]=640; base.sc[3]=528;
    draw.copyPixFmt=copy.copyPixFmt=1;
    draw.vp[0]=336; draw.vp[1]=224;
    draw.vp[2]=152; draw.vp[3]=85;
    draw.sc[0]=draw.sc[1]=0; draw.sc[2]=640; draw.sc[3]=528;
    copy.copy[1]=336|(224<<10);
    copy.copy[2]=151|(84<<10);
    copy.copy[3]=3001;
    end.copy[3]=3002;
    end.copy[9]=6<<4;
    auto before=copy;
    before.copy[1]=330|(220<<10);
    before.copy[3]=3000;
    before.copy[9]=6<<4;
    p.items={base,before,draw,copy,end};
    auto bounds=[&](){return ss_region::bounds(p.items,1,IT_DRAW,IT_COPY,GL_TRIANGLES);};
    auto box=bounds();
    assert(box.left==328 && box.right==490 && box.top==218 && box.bottom==311);
    p.items[2]=base;
    p.items[2].copyPixFmt=1;
    assert(!bounds().valid());
    p.items[2]=draw;
    p.items[2].program=0;
    assert(!bounds().valid());
    p.items[2]=draw;
    p.items[2].type=IT_MARKER;
    assert(!bounds().valid());
    p.items[2]=draw;
    p.items[3].copyPixFmt=3;
    assert(!bounds().valid());
    p.items[3]=copy;
    p.items[3].copy[9]|=1u<<14;
    assert(!bounds().valid());
    p.items[3]=copy;
    p.items.pop_back();
    assert(!bounds().valid());
    p.items.push_back(end);
    if (ss_efb::fetchMode()==1 && (ss_efb::mode()&1)) {
        const bool direct=ss_efb::fetch.enabled();
        std::vector<uint8_t> expected;
        trial.start("2");
        assert(trial.mode==2);
        for (unsigned j=0;j<4;++j) {
            glBindFramebuffer(GL_FRAMEBUFFER,src.fbo);
            glDisable(GL_SCISSOR_TEST);
            glColorMask(1,1,1,1);
            glDepthMask(1);
            glClearColor(.17f,.31f,.73f,.2f);
            glClearDepthf(.62f);
            glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT);
            sTunaSSEfbPf=0; // La entrada de esta prueba está en RGB8.
            ++p.number;
            im.execute(src,nullptr,nullptr,HudMode::Inline,r);
            assert(trial.counts.changes==2 && trial.counts.pairs==unsigned(direct));
            const bool clip=direct && (j==1 || j==2);
            assert(trial.counts.clipped==unsigned(clip));
            assert(trial.counts.saved==(clip ? 2u*(640*528-162*93) : 0u));
            std::vector<uint8_t> output;
            auto read=[&](GLuint fbo,int w,int h,bool depth=false) {
                glBindFramebuffer(GL_FRAMEBUFFER,fbo);
                const size_t n=output.size();
                output.resize(n+4*w*h);
                glReadPixels(0,0,w,h,depth?GL_DEPTH_STENCIL:GL_RGBA,
                             depth?GL_UNSIGNED_INT_24_8:GL_UNSIGNED_BYTE,output.data()+n);
            };
            read(src.fbo,640,528);
            for (size_t k=3;k<output.size();k+=4) assert(output[k]==255);
            read(src.fbo,640,528,true);
            for (unsigned a:{3000u,3001u,3002u}) {
                auto& dst=im.copies.at(copyKey(0,a<<5));
                read(dst.fbo,dst.w,dst.h);
            }
            assert(glGetError()==GL_NO_ERROR);
            if (!j) expected=output;
            else assert(output==expected);
            trial.next();
        }
        assert(!trial.step);
        trial.start(nullptr);
        printf("OK REGION FETCH=%u color, alfa, Z, stencil y tres destinos idénticos\n",unsigned(direct));
    }
    p.items=original;
}
