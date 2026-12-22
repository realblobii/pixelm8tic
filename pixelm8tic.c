#include "global.h"
// ArmorPaint MiniC plugin. The launcher supplies the private job directory.
void *plugin;
char *ready = "@READY@";
char *wake = "@WAKE@";

void wake_worker(){
    buffer_t *signal=sys_string_to_buffer("1");
    iron_file_save_bytes(wake,signal,1);
}
char *job = "";
char *status = "Ready";
project_t *source;
bool expanded = true;
bool uniform_density;
float ppm;
float units;
char *overrides = "";
bool square;
bool small;
bool fill;
float width;
float height;
float count;
float red;
float green;
float blue;
float strength;
float scale;
float started = 0;
int mode;
int soft;
int preset;
int dither;
int state = 0;
string_array_t *modes;
string_array_t *patterns;
string_array_t *palettes;
string_array_t *sampling;

// Keep the previous result on screen while the helper works. The snapshot
// excludes generated fills, including numbered copies from earlier versions.
slot_layer_t *previous;
slot_material_t *previous_material;
buffer_t *visibility;

bool output_name(char *name){
    if(string_equals(name,"Pixelm8tic")){return true;}
    if(!starts_with(name,"Pixelm8tic.")){return false;}
    int n=string_length(name);
    if(n<14){return false;}
    for(int j=11;j<n;j++){
        if(string_index_of("0123456789",substring(name,j,j+1))<0){return false;}
    }
    return true;
}

bool generated(slot_layer_t *layer){
    if(layer==NULL || layer->fill_material==NULL){return false;}
    if(!layer->paint_base || layer->paint_opac || layer->paint_rough || layer->paint_met || layer->paint_nor || layer->paint_occ || layer->paint_height || layer->paint_emis || layer->paint_subs){return false;}
    slot_material_t *mat=layer->fill_material;
    ui_node_canvas_t *canvas=mat->canvas;
    return output_name(layer->name) && output_name(canvas->name);
}

void snapshot(){
    int total=script_layer_count();
    if(visibility==NULL || visibility->length<total){visibility=buffer_create(total);}
    previous=NULL;
    previous_material=NULL;
    for(int i=0;i<total;i++){
        slot_layer_t *l=script_layer_at(i);
        buffer_set_u8(visibility,i,0);
        if(generated(l)){
            if(l->visible || previous==NULL){
                previous=l;
                previous_material=l->fill_material;
            }
            if(l->visible){
                buffer_set_u8(visibility,i,1);
                l->visible=false;
            }
        }
    }
    export_texture_run(job,false);
    for(int k=0;k<total;k++){
        if(buffer_get_u8(visibility,k)!=0){
            slot_layer_t *old=script_layer_at(k);
            old->visible=true;
        }
    }
}

bool refresh(int index){
    if(script_layer_index(previous)<0){return false;}
    if(!generated(previous) || previous->fill_material!=previous_material){return false;}
    // A duplicated material reference may also drive a hand-edited layer.
    for(int i=0;i<script_layer_count();i++){
        slot_layer_t *other=script_layer_at(i);
        if(other!=previous && other->fill_material==previous_material){return false;}
    }
    context_t *ctx=script_get_context();
    slot_material_t *selected=ctx->material;
    script_material_set(previous_material);
    ui_node_t *tex=script_material_get_node("TEX_IMAGE");
    if(tex==NULL){
        script_material_set(selected);
        return false;
    }
    script_material_set_button(tex,0,index);
    script_material_update();
    previous->visible=true;
    script_layer_update(previous);
    if(selected!=previous_material){script_material_set(selected);}
    return true;
}

void finish_fill(slot_layer_t *current){
    // A new paint layer may have been placed above the previous result.
    int top=script_layer_count()-1;
    if(current->parent==NULL && script_layer_index(current)<top){
        script_layer_move(current,top);
    }
    for(int i=0;i<script_layer_count();i++){
        slot_layer_t *l=script_layer_at(i);
        if(l!=current && generated(l)){l->visible=false;}
    }
    context_t *ctx=script_get_context();
    ctx->ddirty=2;
}

void report(char *msg) {
    status = msg;
    console_info(msg);
    base_redraw_ui();
    state = 0;
}

void apply_result(char *path) {
    script_import_asset(path,false);
    int index = script_asset_index(path);
    if(index < 0){report("PNG saved. Import failed.");return;}
    if(!fill){report("Imported into Textures");return;}
    if(refresh(index)){
        finish_fill(previous);
        report("Recalculated base color fill");
        return;
    }
    slot_material_t *mat = script_material_create("Pixelm8tic");
    if(mat == NULL){report("Cannot create material");return;}
    ui_node_t *tex = script_material_create_node_at("TEX_IMAGE",50,240);
    ui_node_t *out = script_material_get_node("OUTPUT_MATERIAL_PBR");
    if(tex == NULL || out == NULL){report("Material nodes unavailable");return;}
    script_material_set_button(tex,0,index);
    script_material_connect(tex,0,out,0);
    script_material_update();
    slot_layer_t *layer = script_layer_new_fill();
    if(layer == NULL){report("Cannot add fill layer");return;}
    script_layer_set_name(layer,"Pixelm8tic");
    layer->paint_opac = false;
    layer->paint_occ = false;
    layer->paint_rough = false;
    layer->paint_met = false;
    layer->paint_nor = false;
    layer->paint_height = false;
    layer->paint_emis = false;
    layer->paint_subs = false;
    finish_fill(layer);
    script_layer_update(layer);
    report("Added base color fill");
}

void save_setting(char *key,char *value){
    buffer_t *bytes=sys_string_to_buffer(value);
    iron_file_save_bytes(string("%s/%s",job,key),bytes,bytes->length);
}

void begin_job() {
    wake_worker();
    started=sys_time();
    state=3;
}

void wait_for_worker(){
    if(sys_time()-started>12){report("Helper unavailable. Run ./Autostart or ./Start");return;}
    if(!iron_file_exists(ready)){return;}
    job = sys_buffer_to_string(script_load_blob(ready));
    char *request = string("%s/request",job);
    if(iron_file_exists(request)){return;}
    source = script_get_project();
    if(uniform_density){
        script_export_mesh(string("%s/model.obj",job));
        save_setting("density",string("%d %f",(int)ppm,units));
        save_setting("overrides",string(" %s",overrides));
        for(int i=0;i<script_layer_count();i++){
            slot_layer_t *l=script_layer_at(i);
            if(l->visible && l->fill_material!=NULL && !generated(l)){
                slot_material_t *m=l->fill_material;
                ui_node_canvas_t *canvas=m->canvas;
                save_setting(string("mat-%d",i),string("%d %s",l->object_mask,canvas->name));
            }
        }
    }
    snapshot();
    int y = height;
    if(square){y = 0;}
    char *a = string("%d %d %d %d %d",(int)width,y,soft,mode,(int)count);
    char *b = string("%d %d %d %d",(int)red,(int)green,(int)blue,preset);
    char *c = string("%d %d %d %d",dither,(int)strength,(int)scale,(int)small);
    buffer_t *data = sys_string_to_buffer(string("%s %s %s",a,b,c));
    iron_file_save_bytes(request,data,data->length);
    wake_worker();
    started = sys_time();
    state = 2;
}

void on_update() {
    if(state == 0){return;}
    iron_delay_idle_sleep();
    if(state == 1){begin_job();return;}
    if(state == 3){wait_for_worker();return;}
    if(sys_time()-started > 90){report("Timeout. Check helper.");return;}
    char *error = string("%s/error",job);
    if(iron_file_exists(error)){report(sys_buffer_to_string(script_load_blob(error)));return;}
    char *done = string("%s/done",job);
    if(iron_file_exists(done)){
        if(source != script_get_project()){report("Project changed. PNG saved.");return;}
        apply_result(sys_buffer_to_string(script_load_blob(done)));
    }
}

void slide(float *v,char *label,int low,int high){
    ui_slider(v,label,low,high,true,1,true,UI_ALIGN_LEFT,true);
}

void reset_defaults(){
    uniform_density = true;
    ppm = 24;
    units = 1;
    overrides = "";
    square = true;
    small = false;
    fill = true;
    width = 128;
    height = 128;
    count = 32;
    red = 5;
    green = 5;
    blue = 5;
    strength = 20;
    scale = 1;
    mode = 0;
    soft = 0;
    preset = 0;
    dither = 1;
}

void on_ui(){
    if(!ui_panel(&expanded,"Pixelm8tic",false,false,false)){return;}
    if(state != 0){ui_text("Processing...",0,0);return;}
    ui_check(&uniform_density,"Uniform texel density","Use the mesh and UV area of each island");
    if(uniform_density){
        ui_row2();
        slide(&ppm,"Pixels / m",1,2048);
        ui_slider(&units,"Units / m",0.01,1000,true,100,true,UI_ALIGN_LEFT,true);
        ui_text_input(&overrides,"Overrides",UI_ALIGN_LEFT,true,false);
        ui_text("Material or object = px/m  (Metal=64;Lock=16)",0,0);
    }
    else {
    ui_row2();
    slide(&width,"Columns",1,2048);
    ui_check(&square,"Square pixels","");
    if(!square){slide(&height,"Rows",1,2048);}
    }
    ui_combo(&soft,sampling,"Sampling",true,UI_ALIGN_LEFT,true);
    ui_combo(&mode,modes,"Color",true,UI_ALIGN_LEFT,true);
    if(mode==0){slide(&count,"Colors",2,256);}
    if(mode==1){
        slide(&red,"Red bits",1,8);
        slide(&green,"Green bits",1,8);
        slide(&blue,"Blue bits",1,8);
    }
    if(mode==2){ui_combo(&preset,palettes,"Palette",true,UI_ALIGN_LEFT,true);}
    if(mode!=3){
        ui_combo(&dither,patterns,"Dither",true,UI_ALIGN_LEFT,true);
        if(dither!=0){
            ui_row2();
            slide(&strength,"Blend %",0,100);
            slide(&scale,"Scale",1,8);
        }
    }
    if(!uniform_density) ui_check(&small,"Save at grid size","Full size keeps sharp edges on the fill layer");
    ui_check(&fill,"Add base color fill","Otherwise only import the PNG");
    ui_row2();
    if(ui_button("Reset Defaults",UI_ALIGN_CENTER,"Restore the starting settings")){reset_defaults();}
    if(ui_button("Pixelate",UI_ALIGN_CENTER,"Recalculate from visible source layers")){state=1;}
    ui_text(status,0,0);
}

void main(){
    reset_defaults();
    modes=string_array_create(4);
    modes->buffer[0]="Generated palette";
    modes->buffer[1]="Per channel";
    modes->buffer[2]="Lookup table";
    modes->buffer[3]="Original colors";
    sampling=string_array_create(2);
    sampling->buffer[0]="Nearest";
    sampling->buffer[1]="Nearest softer";
    patterns=string_array_create(5);
    patterns->buffer[0]="Off";
    patterns->buffer[1]="Bayer 4x4";
    patterns->buffer[2]="Bayer 8x8";
    patterns->buffer[3]="Checker";
    patterns->buffer[4]="Custom dither.png";
    palettes=string_array_create(11);
    palettes->buffer[0]="Sunset";
    palettes->buffer[1]="Lagoon";
    palettes->buffer[2]="Moss";
    palettes->buffer[3]="Sepia";
    palettes->buffer[4]="Arcade";
    palettes->buffer[5]="Silver";
    palettes->buffer[6]="Twilight";
    palettes->buffer[7]="Handheld";
    palettes->buffer[8]="Ember";
    palettes->buffer[9]="Slate";
    palettes->buffer[10]="Custom palette.png";
    plugin=plugin_create();
    wake_worker();
    plugin_notify_on_ui(plugin,on_ui);
    plugin_notify_on_update(plugin,on_update);
}
