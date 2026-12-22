#include "global.h"
// ArmorPaint MiniC plugin. The launcher supplies the private job directory.
void *plugin;
char *ready = "@READY@";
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
    script_layer_update(layer);
    report("Added base color fill");
}

void save_setting(char *key,char *value){
    buffer_t *bytes=sys_string_to_buffer(value);
    iron_file_save_bytes(string("%s/%s",job,key),bytes,bytes->length);
}

void begin_job() {
    if(!iron_file_exists(ready)){report("Start Pixelm8tic launcher");return;}
    job = sys_buffer_to_string(script_load_blob(ready));
    char *request = string("%s/request",job);
    if(iron_file_exists(request)){report("Restart Pixelm8tic launcher");return;}
    source = script_get_project();
    if(uniform_density){
        script_export_mesh(string("%s/model.obj",job));
        save_setting("density",string("%d %f",(int)ppm,units));
        save_setting("overrides",string(" %s",overrides));
        for(int i=0;i<script_layer_count();i++){
            slot_layer_t *l=script_layer_at(i);
            if(l->visible && l->fill_material!=NULL){
                slot_material_t *m=l->fill_material;
                ui_node_canvas_t *canvas=m->canvas;
                save_setting(string("mat-%d",i),string("%d %s",l->object_mask,canvas->name));
            }
        }
    }
    export_texture_run(job,false);
    int y = height;
    if(square){y = 0;}
    char *a = string("%d %d %d %d %d",(int)width,y,soft,mode,(int)count);
    char *b = string("%d %d %d %d",(int)red,(int)green,(int)blue,preset);
    char *c = string("%d %d %d %d",dither,(int)strength,(int)scale,(int)small);
    buffer_t *data = sys_string_to_buffer(string("%s %s %s",a,b,c));
    iron_file_save_bytes(request,data,data->length);
    started = sys_time();
    state = 2;
}

void on_update() {
    if(state == 0){return;}
    iron_delay_idle_sleep();
    if(state == 1){begin_job();return;}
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
    if(ui_button("Pixelate",UI_ALIGN_CENTER,"Uses current export settings")){state=1;}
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
    plugin_notify_on_ui(plugin,on_ui);
    plugin_notify_on_update(plugin,on_update);
}
