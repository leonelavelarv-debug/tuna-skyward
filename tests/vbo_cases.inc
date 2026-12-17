// Verificar cada palabra de los lotes consumidos por GLES, no solo los contadores.
static void vboCases() {
    using Token=std::shared_ptr<const std::vector<uint16_t>>;
    auto token=[](){return std::make_shared<const std::vector<uint16_t>>(3,1);};
    std::vector<Token> keys{token(),token(),token()};
    std::vector<Item> items;
    std::vector<uint32_t> src;
    GLuint b=0;
    glGenBuffers(1,&b);
    glBindBuffer(GL_ARRAY_BUFFER,b);
    size_t cap=100000*4;
    glBufferData(GL_ARRAY_BUFFER,cap,nullptr,GL_DYNAMIC_DRAW);
    ss_vbo::Slot slot;
    ss_vbo::Sample sample;
    auto add=[&](unsigned k,unsigned n,unsigned seed,unsigned draws=1) {
        Item it{};
        it.type=IT_DRAW;
        it.ssMesh=k;
        it.draws=draws;
        it.firstWord=uint32_t(src.size());
        for (unsigned i=0;i<n;++i) src.push_back(seed*100000+i);
        it.endWord=uint32_t(src.size());
        items.push_back(it);
    };
    auto run=[&](){
        sample={};
        assert(slot.upload(items,IT_DRAW,keys,src.data(),src.size(),b,cap,sample));
        auto* ptr=static_cast<const uint32_t*>(glMapBufferRange(GL_ARRAY_BUFFER,0,cap,GL_MAP_READ_BIT));
        assert(ptr);
        for (const auto& it:items) {
            if (it.type!=IT_DRAW) continue;
            const size_t words=it.endWord-it.firstWord;
            assert(it.ssWord+words<=cap/4);
            assert(!std::memcmp(src.data()+it.firstWord,ptr+it.ssWord,words*4));
        }
        assert(glUnmapBuffer(GL_ARRAY_BUFFER)==GL_TRUE);
        assert(glGetError()==GL_NO_ERROR);
        items.clear();
        src.clear();
    };
    add(0,5000,8); add(1,20000,1); add(2,12000,2); add(3,36000,3);
    run();
    assert(!sample.saved);
    add(3,36000,3); add(2,12000,2); add(0,20000,12); add(1,20000,1);
    run();
    assert(sample.hits==3 && sample.saved==68000*4);
    // Los mismos índices bajo un nuevo propietario representan otra versión.
    keys[1]=token();
    add(2,12000,9); add(0,20000,11); add(3,36000,3); add(1,20000,1);
    run();
    assert(sample.hits==2 && sample.saved==56000*4);
    // Desaparece una malla, la misma lista vuelve a dibujarse, y un lote
    // combinado lleva el identificador de la primera lista, pero cambia.
    for (unsigned i=0;i<50;++i) {
        add(2,12000,9);
        add(1,20000,i+10,2);
        items.push_back(Item{});
        items.back().type=IT_COPY;
        add(3,36000,3);
        if (i%2) add(2,12000,9);
        add(0,3000+i*300,70+i);
        run();
        assert(sample.saved<=48000*4);
    }
    add(1,20000,1); add(0,50000,2);
    auto valid=[&](){return slot.upload(items,IT_DRAW,keys,src.data(),src.size(),b,cap,sample);};
    items.back().firstWord=123;
    assert(!valid());
    items.back().firstWord=20000;
    items.front().ssMesh=99;
    assert(!valid());
    items.front().ssMesh=1;
    cap=4096;
    assert(!valid());
    slot.clear();
    glDeleteBuffers(1,&b);
    ss_vbo::Trial t;
    t.start("1");
    assert(t.request.load()==2);
    t.start(nullptr);
    assert(!t.request.load());
    puts("OK VBO orden, continuidad, cambios, lotes mixtos, límites y lectura exacta");
}
