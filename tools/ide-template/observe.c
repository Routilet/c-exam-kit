/* C99 source observation draft generator. No external tools or dependencies.
 * Deliberately restricted to ordinary course-style declarations and statements.
 * The input file is never modified. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <ctype.h>
#include <stdarg.h>

/* @QUESTION_PATHS@ */

#ifdef _WIN32
#include <windows.h>
#else
#include <unistd.h>
#endif
static inline int exam_obs_color_enabled(void)
{
    static int enabled=-1;
    if(enabled<0) {
        const char *term=getenv("TERM");
        enabled=0;
        if(getenv("NO_COLOR")) return 0;
#ifdef _WIN32
        {
            HANDLE h=GetStdHandle(STD_ERROR_HANDLE);
            DWORD mode;
            if(h!=INVALID_HANDLE_VALUE && GetConsoleMode(h,&mode))
                enabled=SetConsoleMode(h,mode|4)!=0;
        }
#else
        enabled=isatty(2) && term && strcmp(term,"dumb");
#endif
    }
    return enabled;
}
static inline void exam_obs_color(int red)
{
    if(exam_obs_color_enabled()) fputs(red?"\033[1;31m":"\033[1;33m",stderr);
}
static inline void exam_obs_reset(void)
{
    if(exam_obs_color_enabled()) fputs("\033[0m",stderr);
}
static inline void exam_obs_notice(const char *message,int red)
{
    exam_obs_color(red); fputs(message,stderr); exam_obs_reset();
}

static const char exam_obs_color_source[] =
    "#ifdef _WIN32\n"
    "#include <windows.h>\n"
    "#else\n"
    "#include <unistd.h>\n"
    "#endif\n"
    "static inline int exam_obs_color_enabled(void)\n"
    "{\n"
    "    static int enabled=-1;\n"
    "    if(enabled<0) {\n"
    "        const char *term=getenv(\"TERM\");\n"
    "        enabled=0;\n"
    "        if(getenv(\"NO_COLOR\")) return 0;\n"
    "#ifdef _WIN32\n"
    "        {\n"
    "            HANDLE h=GetStdHandle(STD_ERROR_HANDLE);\n"
    "            DWORD mode;\n"
    "            if(h!=INVALID_HANDLE_VALUE && GetConsoleMode(h,&mode))\n"
    "                enabled=SetConsoleMode(h,mode|4)!=0;\n"
    "        }\n"
    "#else\n"
    "        enabled=isatty(2) && term && strcmp(term,\"dumb\");\n"
    "#endif\n"
    "    }\n"
    "    return enabled;\n"
    "}\n"
    "static inline void exam_obs_color(int red)\n"
    "{\n"
    "    if(exam_obs_color_enabled()) fputs(red?\"\\033[1;31m\":\"\\033[1;33m\",stderr);\n"
    "}\n"
    "static inline void exam_obs_reset(void)\n"
    "{\n"
    "    if(exam_obs_color_enabled()) fputs(\"\\033[0m\",stderr);\n"
    "}\n"
    "static inline void exam_obs_notice(const char *message,int red)\n"
    "{\n"
    "    exam_obs_color(red); fputs(message,stderr); exam_obs_reset();\n"
    "}\n"
    "\n";


#define MAX_SOURCE (2UL * 1024 * 1024)
#define MAX_TOK 150000
#define MAX_OBS 256
#define MAX_TYPES 128
#define MAX_FIELDS 64
#define MAX_EDIT 30000
#define MAX_DEPTH 32
#define NAME 96
#define EXPR 768

enum { OTHER, IDENT, LITERAL };
enum { T_SIGNED, T_UNSIGNED, T_CHAR, T_BOOL, T_FLOAT, T_DOUBLE, T_LONGDOUBLE, T_STRUCT };
typedef struct { size_t start, end; int kind, line, mate; } Token;
typedef struct { int after, line, used; char args[256]; } Mark;
typedef struct {
    int base, ptr, dims;
    char name[NAME];
    int initialized;
} Decl;
typedef struct {
    char tag[NAME], alias[NAME];
    int count, complete, omitted;
    Decl field[MAX_FIELDS];
} Struct;
typedef struct {
    Decl decl;
    int begin, end, line, parameter, global, enabled, mark;
    char range[2][NAME];
    char members[256];
} Watch;
typedef struct { size_t pos; int order; char *text; } Edit;

static char *source;
static size_t length;
static Token tok[MAX_TOK];
static Mark marks[MAX_OBS * 2];
static Struct types[MAX_TYPES];
static Watch watches[MAX_OBS];
static Edit edits[MAX_EDIT];
static int nt, nm, ns, nw, ne, skipped, points;
static FILE *out;
static int depth;

static void die(const char *s)
{
    exam_obs_color(1);
    fprintf(stderr, "[ERROR] Observation generation failed: %s\n", s);
    exam_obs_reset();
    remove("output/debug.tmp");
    exit(EXIT_FAILURE);
}
static void warn_at(int line, const char *s)
{
    exam_obs_color(0);
    fprintf(stderr, "[WARN L%d] Skipped: %s\n", line, s);
    exam_obs_reset();
    ++skipped;
}
static int id_start(unsigned char c)
{
    return (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || c == '_';
}
static int id_char(unsigned char c)
{
    return id_start(c) || (c >= '0' && c <= '9');
}
static int eq(int i, const char *s)
{
    return i >= 0 && i < nt && tok[i].end-tok[i].start == strlen(s)
        && !memcmp(source+tok[i].start,s,strlen(s));
}
static int name_of(int i, char *dst)
{
    size_t n;
    if (i < 0 || i >= nt || tok[i].kind != IDENT) return 0;
    n=tok[i].end-tok[i].start;
    if (n >= NAME) return 0;
    memcpy(dst,source+tok[i].start,n); dst[n]=0;
    return 1;
}
static int line_at(int i) { return i>=0 && i<nt ? tok[i].line : 1; }
static int next(int i) { return tok[i].mate>i ? tok[i].mate+1 : i+1; }
static void marker(size_t a,size_t b,int line)
{
    size_t n;
    while(a<b && isspace((unsigned char)source[a])) ++a;
    if(b-a<4 || memcmp(source+a,"@obs",4)) return;
    a+=4;
    if(a<b && !isspace((unsigned char)source[a]) && source[a]!=':') return;
    while(a<b && isspace((unsigned char)source[a])) ++a;
    while(b>a && isspace((unsigned char)source[b-1])) --b;
    n=b-a;
    if(n>=sizeof marks[0].args || nm==(int)(sizeof marks/sizeof marks[0]))
        die("too many or too long observation markers");
    marks[nm].after=nt; marks[nm].line=line;
    memcpy(marks[nm].args,source+a,n); marks[nm].args[n]=0; ++nm;
}
static void add_edit(size_t pos,int order,const char *text);
static void lex(void)
{
    static int stack[MAX_TOK];
    int top=0,line=1,bol=1;
    size_t i=0;
    while(i<length) {
        size_t a=i;
        int kind=OTHER,c=(unsigned char)source[i],begin_line=line;
        if(c=='\n') { ++line; bol=1; ++i; continue; }
        if(isspace(c)) { ++i; continue; }
        if(c=='#' && bol) {
            /* Preprocessor directives are not statements; conditional
             * compilation is deliberately outside the supported subset. */
            size_t p=i+1;
            while(p<length && (source[p]==' ' || source[p]=='\t')) ++p;
            /* Rebase quoted relative includes for output/debug.c. */
            if(!strncmp(source+p,"include",7) && !id_char((unsigned char)source[p+7])) {
                size_t q=p+7;
                while(q<length && (source[q]==' ' || source[q]=='\t')) ++q;
                if(q<length && source[q]=='"' && q+1<length
                   && source[q+1]!='/' && source[q+1]!='\\'
                   && !(q+2<length && source[q+2]==':'))
                    add_edit(q+1,0,"../");
            }
            if(!strncmp(source+p,"if",2) || !strncmp(source+p,"else",4)
                    || !strncmp(source+p,"elif",4) || !strncmp(source+p,"endif",5))
                die("conditional preprocessing is not supported");
            while(i<length && source[i]!='\n') {
                if(source[i]=='\\' && i+1<length && source[i+1]=='\n') {
                    i+=2; ++line;
                } else ++i;
            }
            continue;
        }
        if(c=='/' && i+1<length && source[i+1]=='/') {
            i+=2; a=i;
            while(i<length && source[i]!='\n') ++i;
            marker(a,i,line); continue;
        }
        if(c=='/' && i+1<length && source[i+1]=='*') {
            i+=2; a=i;
            while(i+1<length && !(source[i]=='*' && source[i+1]=='/')) {
                if(source[i]=='\n') { ++line; bol=1; }
                ++i;
            }
            if(i+1>=length) die("unterminated comment");
            marker(a,i,begin_line); i+=2; continue;
        }
        bol=0;
        if(id_start((unsigned char)c)) {
            kind=IDENT; ++i;
            while(i<length && id_char((unsigned char)source[i])) ++i;
        } else if(c=='"' || c=='\'') {
            int closed=0;
            kind=LITERAL; ++i;
            while(i<length) {
                if(source[i]=='\n') die("continued or unterminated literal");
                if(source[i++]==c) { closed=1; break; }
                if(source[i-1]=='\\' && i<length) {
                    if(source[i]=='\n') die("continued literal");
                    ++i;
                }
            }
            if(!closed) die("unterminated literal");
        } else {
            ++i;
            if(i<length && ((strchr("+-*/%&|^!=<>",c) && source[i]=='=')
                    || (strchr("+-&|<>",c) && source[i]==c)
                    || (c=='-' && source[i]=='>'))) {
                ++i;
                if(i<length && (c=='<' || c=='>') && source[i-1]==c
                        && source[i]=='=') ++i;
            }
        }
        if(nt==MAX_TOK) die("too many tokens");
        tok[nt]=(Token){a,i,kind,begin_line,-1};
        if(c=='(' || c=='[' || c=='{') stack[top++]=nt;
        if(c==')' || c==']' || c=='}') {
            int j;
            if(!top) die("unbalanced delimiters");
            j=stack[--top];
            if(!eq(j,c==')'?"(":c==']'?"[":"{")) die("unbalanced delimiters");
            tok[j].mate=nt; tok[nt].mate=j;
        }
        ++nt;
    }
    if(top) die("unbalanced delimiters");
}
static int qualifier(int i)
{
    return eq(i,"const") || eq(i,"volatile") || eq(i,"static") ||
        eq(i,"register") || eq(i,"auto") || eq(i,"extern") || eq(i,"restrict");
}
/* Type IDs >= T_STRUCT refer to a known, complete or forward-declared struct. */
static int type_at(int *p,int end)
{
    int i=*p,base=-1,uns=0,longs=0,found=0,j;
    while(i<end && qualifier(i)) ++i;
    if(eq(i,"struct")) {
        ++i;
        for(j=0;j<ns;++j) if(types[j].tag[0] && eq(i,types[j].tag)) break;
        if(j==ns) return -1;
        *p=i+1; return T_STRUCT+j;
    }
    for(j=0;j<ns;++j) if(types[j].alias[0] && eq(i,types[j].alias)) {
        *p=i+1; return T_STRUCT+j;
    }
    while(i<end) {
        if(qualifier(i)) { ++i; continue; }
        if(eq(i,"unsigned")) { uns=1; found=1; }
        else if(eq(i,"signed") || eq(i,"int") || eq(i,"short")) found=1;
        else if(eq(i,"long")) { ++longs; found=1; }
        else if(eq(i,"char")) { base=T_CHAR; found=1; }
        else if(eq(i,"float")) { base=T_FLOAT; found=1; }
        else if(eq(i,"double")) { base=T_DOUBLE; found=1; }
        else if(eq(i,"bool") || eq(i,"_Bool")) { base=T_BOOL; found=1; }
        else if(eq(i,"size_t")) { base=T_UNSIGNED; found=1; }
        else break;
        ++i;
    }
    if(!found) return -1;
    if(base==T_DOUBLE && longs) base=T_LONGDOUBLE;
    if(base==T_CHAR && uns) base=T_UNSIGNED;
    *p=i; return base<0 ? (uns?T_UNSIGNED:T_SIGNED) : base;
}
/* Recognize a restricted declarator, not arbitrary C declarator grammar. */
static int declarator(int a,int b,int base,Decl *d)
{
    int i=a;
    memset(d,0,sizeof *d); d->base=base;
    while(i<b && eq(i,"*")) { ++d->ptr; ++i; while(i<b && qualifier(i)) ++i; }
    if(i>=b || !name_of(i++,d->name)) return 0;
    while(i<b && eq(i,"[")) { ++d->dims; i=next(i); }
    if(i<b && eq(i,"=")) { d->initialized=1; i=b; }
    return i==b && d->ptr<=1 && d->dims<=2 && !(d->ptr && d->dims);
}
static int split_end(int a,int b)
{
    while(a<b && !eq(a,",")) a=next(a);
    return a;
}
static int declarations(int a,int b,Decl *dest,int cap)
{
    int base=type_at(&a,b),count=0;
    if(base<0 || a==b) return 0;
    while(a<b) {
        int e=split_end(a,b);
        if(count==cap || !declarator(a,e,base,&dest[count])) return 0;
        ++count; a=e+1;
    }
    return count;
}
static int semi(int a,int end)
{
    while(a<end && !eq(a,";")) a=next(a);
    return a;
}
/* Parse ordinary named and typedef struct definitions. Fields use the same
 * declaration reader as watched objects, so nested arrays/structs compose. */
static int struct_def(int a,int end)
{
    int td=eq(a,"typedef"),i=a+td,j,k,close,old=-1;
    char tag[NAME]="",alias[NAME]="";
    if(!eq(i,"struct")) return a;
    ++i;
    if(name_of(i,tag)) ++i;
    if(!eq(i,"{")) return a;
    close=tok[i].mate;
    if(close<0 || close>=end) return a;
    k=close+1;
    if(td) { if(!name_of(k++,alias)) return a; }
    if(!eq(k,";") || (!tag[0] && !alias[0])) return a;
    for(j=0;j<ns;++j) if(tag[0] && !strcmp(types[j].tag,tag)) old=j;
    if(old<0) { if(ns==MAX_TYPES) die("too many struct types"); old=ns++; }
    strcpy(types[old].tag,tag); strcpy(types[old].alias,alias);
    /* Exam Kit provides typedef struct Record Record. */
    if(!strcmp(tag,"Record") && !alias[0]) strcpy(types[old].alias,"Record");
    types[old].count=0; types[old].complete=1; types[old].omitted=0;
    for(j=i+1;j<close;) {
        int e=semi(j,close),n;
        n=declarations(j,e,types[old].field+types[old].count,
            MAX_FIELDS-types[old].count);
        if(!n) { types[old].omitted++; warn_at(line_at(j),"unsupported struct member"); }
        else types[old].count+=n;
        j=e+1;
    }
    return k+1;
}
static int safe_range(const char *s)
{
    size_t i=0;
    if(!*s) return 0;
    if(id_start((unsigned char)*s)) {
        for(i=1;s[i];++i) if(!id_char((unsigned char)s[i])) return 0;
    } else {
        for(i=0;s[i];++i) if(s[i]<'0' || s[i]>'9') return 0;
        /* avoid octal/overflow surprises and giant decimal literals */
        if(i>9 || (i>1 && s[0]=='0')) return 0;
    }
    return 1;
}
static int config(Watch *w,const char *args)
{
    char buf[256],*p,*colon;
    int n=0,allowed=w->decl.dims ? w->decl.dims : w->decl.ptr;
    strcpy(buf,args);
    colon=strchr(buf,':');
    if(colon) {
        *colon++=0;
        if(w->decl.base<T_STRUCT) return 0;
        while(isspace((unsigned char)*colon)) ++colon;
        if(!*colon) return 0;
        for(p=colon;*p;++p)
            if(!id_char((unsigned char)*p) && !isspace((unsigned char)*p)) return 0;
        strcpy(w->members,colon);
    }
    p=buf;
    while(*p) {
        char *q;
        while(isspace((unsigned char)*p)) ++p;
        if(!*p) break;
        q=p;
        while(*q && !isspace((unsigned char)*q)) ++q;
        if(*q) *q++=0;
        if(n>=allowed || strlen(p)>=NAME || !safe_range(p)) return 0;
        strcpy(w->range[n++],p); p=q;
    }
    return !n || n==allowed;
}
static void add_edit(size_t pos,int order,const char *text)
{
    size_t n=strlen(text)+1;
    if(ne==MAX_EDIT) die("too many edits");
    edits[ne].text=malloc(n);
    if(!edits[ne].text) die("out of memory");
    memcpy(edits[ne].text,text,n);
    edits[ne].pos=pos; edits[ne].order=order; ++ne;
}
static void register_watch(Decl d,int mark,int begin,int end,int param,int global)
{
    Watch *w;
    if(nw==MAX_OBS) die("too many watched variables");
    w=&watches[nw]; memset(w,0,sizeof *w); w->decl=d;
    w->begin=begin; w->end=end; w->line=marks[mark].line;
    w->parameter=param; w->global=global; w->mark=mark;
    if(!config(w,marks[mark].args)) { warn_at(w->line,"unsupported @obs configuration"); return; }
    if(d.base>=T_STRUCT && !types[d.base-T_STRUCT].complete) {
        warn_at(w->line,"incomplete struct"); return;
    }
    if(w->members[0] && d.base>=T_STRUCT) {
        char list[256], *p; Struct *st=&types[d.base-T_STRUCT];
        strcpy(list,w->members);
        for(p=strtok(list," \t\r\n");p;p=strtok(NULL," \t\r\n")) {
            int j; char msg[300];
            for(j=0;j<st->count;++j) if(!strcmp(p,st->field[j].name)) break;
            if(j==st->count) { snprintf(msg,sizeof msg,"unknown or unsupported member: %s",p); warn_at(w->line,msg); }
        }
    }
    w->enabled=1; ++nw;
}
static void observe_decl(int a,int b,int after,int scope_end,int param,int global)
{
    Decl ds[MAX_FIELDS];
    int m,i,n;
    for(m=0;m<nm;++m) {
        if(marks[m].used || marks[m].after!=after) continue;
        /* A trailing line comment must belong to the declaration itself. */
        if(marks[m].line!=line_at(after-1)) continue;
        marks[m].used=1;
        n=declarations(a,b,ds,MAX_FIELDS);
        if(!n) { warn_at(marks[m].line,"unsupported marked declaration"); continue; }
        for(i=0;i<n;++i) {
            if(param && ds[i].dims) {
                if(ds[i].dims!=1) { warn_at(marks[m].line,"multidimensional array parameter"); continue; }
                ds[i].dims=0; ds[i].ptr=1;
            }
            register_watch(ds[i],m,after,scope_end,param,global);
        }
    }
}
static int assignment(int i)
{
    return eq(i,"=")||eq(i,"+=")||eq(i,"-=")||eq(i,"*=")||eq(i,"/=")||
        eq(i,"%=")||eq(i,"&=")||eq(i,"|=")||eq(i,"^=")||eq(i,"<<=")||eq(i,">>=");
}
static int mention(int a,int b,const char *name)
{
    int i;
    for(i=a;i<b;++i) if(eq(i,name) && !eq(i-1,".") && !eq(i-1,"->")) return 1;
    return 0;
}
static int worth(int a,int b,Watch *w)
{
    int i,j,call=0,changed=0;
    const char *name=w->decl.name;
    if(eq(a,"return")||eq(a,"break")||eq(a,"continue")||eq(a,"goto")) return 0;
    for(i=a;i<b;++i) {
        if(tok[i].kind==IDENT && eq(i+1,"(") &&
           !eq(i,"sizeof") && !eq(i,"printf") && !eq(i,"fprintf") && !eq(i,"puts"))
            call=1;
        if(!eq(i,name)||eq(i-1,".")||eq(i-1,"->")) continue;
        j=i+1;
        while(j<b) {
            if(eq(j,"[")) j=next(j);
            else if(eq(j,".")||eq(j,"->")) j+=2;
            else break;
        }
        if(assignment(j)||eq(j,"++")||eq(j,"--")||eq(i-1,"++")||eq(i-1,"--")) changed=1;
        if(eq(i-1,"*") && (eq(i-2,"++")||eq(i-2,"--"))) changed=1;
    }
    /* Do not infer initialization: observe all likely writes. */
    return changed || (call && mention(a,b,name));
}
static void point(int w,int token,size_t pos)
{
    char s[256];
    int line=line_at(token);
    snprintf(s,sizeof s," /* OBS */ EXAM_OBS_%d(%d, %s);",
        w,line,watches[w].decl.name);
    add_edit(pos,10+w,s); ++points;
}
static int hidden(int w,int a)
{
    int j;
    for(j=w+1;j<nw;++j)
        if(watches[j].begin<=a && a<watches[j].end &&
           !strcmp(watches[j].decl.name,watches[w].decl.name)) return 1;
    return 0;
}
static void shadow_decl(Decl d,int a,int end,int old)
{
    int j;
    for(j=0;j<old;++j) if(watches[j].begin<=a && a<watches[j].end &&
        !strcmp(d.name,watches[j].decl.name)) {
        if(nw==MAX_OBS) die("too many shadowed variables");
        memset(&watches[nw],0,sizeof watches[nw]);
        watches[nw].decl=d; watches[nw].begin=a; watches[nw].end=end;
        ++nw; break;
    }
}
static void observe_changes(int a,int b,int limit,int token,size_t pos,int scope)
{
    int i;
    for(i=0;i<limit;++i) if(watches[i].enabled && watches[i].begin<=a &&
       a<watches[i].end && !hidden(i,scope) && mention(a,b,watches[i].decl.name)
       && worth(a,b,&watches[i])) {
        if(eq(a,"free") && watches[i].decl.ptr) {
            warn_at(line_at(a),"pointer observation after free omitted");
            continue;
        }
        point(i,token,pos);
    }
}
static void simple(int a,int b,int scope_end,int wrap)
{
    Decl ds[MAX_FIELDS];
    int n,i,old=nw,oldne=ne;
    if(a>=b) return;
    n=declarations(a,b,ds,MAX_FIELDS);
    if(n) {
        /* Hide outer watches when a local declaration shadows them,
         * including unmarked declarations, by registering a silent scope. */
        for(i=0;i<n;++i) shadow_decl(ds[i],a,scope_end,old);
        observe_decl(a,b,b+1,scope_end,0,0);
        for(i=old;i<nw;++i)
            if(watches[i].enabled && watches[i].decl.initialized && !hidden(i,b+1))
                point(i,b,tok[b].end);
        observe_changes(a,b,old,b,tok[b].end,b);
    } else {
        observe_changes(a,b,nw,b,tok[b].end,a);
    }
    if(wrap && ne>oldne) {
        add_edit(tok[a].start,0,"{ ");
        add_edit(tok[b].end,MAX_OBS+20," }");
    }
}
static int statement(int a,int end,int scope_end,int wrap);
static void block(int a,int b)
{
    int i=a+1;
    while(i<b) {
        int j=statement(i,b,b,0);
        if(j<=i) die("cannot locate statement boundary");
        i=j;
    }
}
static void entry_points(int first,int after,int brace)
{
    int i;
    for(i=first;i<nw;++i)
        if(watches[i].enabled && watches[i].begin==after) point(i,brace,tok[brace].end);
}
static int statement(int a,int end,int scope_end,int wrap)
{
    int b,c,i,old,loop_shadows=-1,loop_shadow_end=-1;
    if(++depth>MAX_DEPTH) die("statement nesting too deep");
    if(a>=end) { --depth; return a; }
    if(eq(a,"{")) {
        b=tok[a].mate; block(a,b); i=b+1;
    } else if((eq(a,"if")||eq(a,"while")||eq(a,"for")||eq(a,"switch")) && eq(a+1,"(")) {
        b=tok[a+1].mate; c=b+1; old=nw;
        if(eq(a,"for")) {
            int init=semi(a+2,b);
            if(init<b) {
                Decl ds[MAX_FIELDS]; int count=declarations(a+2,init,ds,MAX_FIELDS),j;
                loop_shadows=nw;
                for(j=0;j<count;++j) shadow_decl(ds[j],a,eq(c,"{")?tok[c].mate:end,old);
                loop_shadow_end=nw;
            }
            if(eq(c,"{") && init<b) {
                /* The marker immediately precedes the initializer semicolon. */
                observe_decl(a+2,init,init,tok[c].mate,0,0);
                for(i=old;i<nw;++i) if(watches[i].enabled && watches[i].decl.initialized)
                    point(i,c,tok[c].end);
            }
        }
        if(eq(c,"{") && !eq(a,"switch"))
            observe_changes(a+2,b,old,a,tok[c].end,c+1);
        i=statement(c,end,scope_end,1);
        if(eq(a,"if") && eq(i,"else")) {
            if(eq(i+1,"{")) observe_changes(a+2,b,old,a,tok[i+1].end,i+2);
            i=statement(i+1,end,scope_end,1);
        }
        if(!wrap && i>a && !eq(a,"switch"))
            observe_changes(a+2,b,old,a,tok[i-1].end,a);
        if(loop_shadows>=0)
            for(b=loop_shadows;b<loop_shadow_end;++b) watches[b].end=i;
    } else if(eq(a,"do")) {
        c=statement(a+1,end,scope_end,1);
        if(!eq(c,"while")||!eq(c+1,"(")) die("unsupported do statement");
        i=tok[c+1].mate+1; if(eq(i,";")) ++i;
    } else if(eq(a,"case")||eq(a,"default")) {
        /* A label is not an insertion site. Skip to its colon. */
        for(i=a+1;i<end&&!eq(i,":");i=next(i)) {}
        if(i<end) ++i;
    } else if(tok[a].kind==IDENT && eq(a+1,":")) {
        i=a+2;
    } else {
        b=semi(a,end);
        if(b==end) { warn_at(line_at(a),"unsupported statement boundary"); i=end; }
        else { simple(a,b,scope_end,wrap); i=b+1; }
    }
    --depth; return i;
}
static void scan(void)
{
    int i=0;
    while(i<nt) {
        int j=struct_def(i,nt),k,done=0;
        if(j!=i) { i=j; continue; }
        for(k=i;k<nt;k=next(k)) {
            if(eq(k,"(") && eq(tok[k].mate+1,"{")) {
                int par=tok[k].mate,brace=par+1,end=tok[brace].mate;
                int a=k+1,b,old=nw;
                while(a<par) {
                    Decl ds[MAX_FIELDS]; int count,j;
                    b=split_end(a,par);
                    count=declarations(a,b,ds,MAX_FIELDS);
                    for(j=0;j<count;++j) shadow_decl(ds[j],brace+1,end,old);
                    observe_decl(a,b,b,end,1,0);
                    a=b+1;
                }
                /* Parameter watch begins at body, after all parameters. */
                for(a=old;a<nw;++a) watches[a].begin=brace+1;
                entry_points(old,brace+1,brace);
                block(brace,end); i=end+1; done=1; break;
            }
            if(eq(k,";")) {
                observe_decl(i,k,k+1,nt,0,1);
                i=k+1; done=1; break;
            }
        }
        if(!done) { warn_at(line_at(i),"unsupported file-scope declaration"); break; }
    }
}
static int has_member(const char *list,const char *name)
{
    size_t n=strlen(name);
    if(!*list) return 1;
    while(*list) {
        const char *p;
        while(isspace((unsigned char)*list)) ++list;
        p=list;
        while(*p && !isspace((unsigned char)*p)) ++p;
        if((size_t)(p-list)==n && !memcmp(list,name,n)) return 1;
        list=p;
    }
    return 0;
}
/* Each output statement occupies its own continuation line. Macro arguments
 * refer to the original object, so local struct types and VLAs need no
 * generated global functions with knowledge of those types. */
static void emit(const char *fmt,...)
{
    va_list args;
    va_start(args,fmt); vfprintf(out,fmt,args); va_end(args);
    fputs(" \\\n",out);
}
static void expr(char *dst,const char *fmt,...)
{
    int n;
    va_list args;
    va_start(args,fmt); n=vsnprintf(dst,EXPR,fmt,args); va_end(args);
    if(n<0 || n>=EXPR) die("nested expression too long");
}
static void value(Decl d,const char *x,const char *r0,const char *r1,
                  const char *members,int level)
{
    char y[EXPR],cap[EXPR],lim[EXPR];
    int i,def=d.base>=T_STRUCT?5:10,printed=0;
    if(level>=12) { emit("fputs(\"...\", stderr);"); return; }
    if(d.ptr) {
        emit("if ((%s) == NULL) exam_obs_notice(\"NULL\",1); else {",x);
        d.ptr=0;
        if(d.base==T_CHAR && !*r0) emit("exam_obs_string((%s), 100, 0);",x);
        else if(*r0) {
            emit("long long exam_obs_n%d = (long long)(%s);",level,r0);
            emit("if (exam_obs_n%d < 0) { exam_obs_color(0); fprintf(stderr, \"[WARN: negative length %%lld] \", exam_obs_n%d); exam_obs_reset(); }",level,level);
            emit("fputc('[', stderr);");
            emit("for (long long exam_obs_i%d=0; exam_obs_i%d<exam_obs_n%d; ++exam_obs_i%d) {",level,level,level,level);
            emit("if (exam_obs_i%d) fputs(\", \", stderr);",level);
            expr(y,"(%s)[exam_obs_i%d]",x,level);
            value(d,y,"","",members,level+1);
            emit("} fputc(']', stderr);");
        } else {
            expr(y,"*(%s)",x); value(d,y,"","",members,level+1);
        }
        emit("}"); return;
    }
    if(d.dims) {
        expr(cap,"(sizeof(%s)/sizeof((%s)[0]))",x,x);
        if(d.base==T_CHAR && d.dims==1 && !*r0) {
            emit("exam_obs_string((%s), %s, 1);",x,cap); return;
        }
        if(d.dims==2) def=5;
        if(!strcmp(r0,"@default5")) expr(lim,"5"); else if(*r0) expr(lim,"(%s)",r0); else expr(lim,"%d",def);
        emit("long long exam_obs_n%d = (long long)%s;",level,lim);
        emit("if (exam_obs_n%d < 0) { exam_obs_color(0); fprintf(stderr, \"[WARN: negative length %%lld] \", exam_obs_n%d); exam_obs_reset(); exam_obs_n%d=0; }",level,level,level);
        if(*r0 && strcmp(r0,"@default5")) emit("if ((unsigned long long)exam_obs_n%d > %s) { exam_obs_color(0); fprintf(stderr, \"[WARN: requested %%lld, capacity %%zu] \", exam_obs_n%d, (size_t)%s); exam_obs_reset(); }",level,cap,level,cap);
        emit("if ((unsigned long long)exam_obs_n%d > %s)",level,cap);
        emit("exam_obs_n%d = (long long)%s;",level,cap);
        emit("if ((unsigned long long)exam_obs_n%d < %s)",level,cap);
        emit("fprintf(stderr, \"[first %%lld] \", exam_obs_n%d);",level);
        emit("fputc('[', stderr);");
        emit("for (long long exam_obs_i%d=0; exam_obs_i%d<exam_obs_n%d; ++exam_obs_i%d) {",level,level,level,level);
        emit("if (exam_obs_i%d) fputs(\", \", stderr);",level);
        if(d.dims==2) emit("fprintf(stderr, \"\\n  [%%lld] \", exam_obs_i%d);",level);
        expr(y,"(%s)[exam_obs_i%d]",x,level);
        --d.dims;
        value(d,y,d.dims?(*r1?r1:"@default5"):"","",members,level+1);
        emit("} fputc(']', stderr);"); return;
    }
    if(d.base>=T_STRUCT) {
        Struct *s=&types[d.base-T_STRUCT];
        emit("fputc('{', stderr);");
        for(i=0;i<s->count;++i) {
            Decl f=s->field[i];
            if(!has_member(members,f.name)) continue;
            emit("fputs(\"%s%s=\", stderr);",printed?", ":"",f.name);
            expr(y,"(%s).%s",x,f.name);
            if(f.ptr) emit("if ((%s)==NULL) exam_obs_notice(\"NULL\",1); else fprintf(stderr, \"%%p\", (void *)(%s));",y,y);
            else value(f,y,"","","",level+1);
            printed=1;
        }
        if(s->omitted) emit("exam_obs_notice(\"%s<unsupported members>\",0);",printed?", ":"");
        emit("fputc('}', stderr);"); return;
    }
    switch(d.base) {
    case T_SIGNED: emit("fprintf(stderr, \"%%lld\", (long long)(%s));",x); break;
    case T_UNSIGNED: emit("fprintf(stderr, \"%%llu\", (unsigned long long)(%s));",x); break;
    case T_CHAR: emit("exam_obs_char((unsigned char)(%s), '\\'');",x); break;
    case T_BOOL: emit("fputs((%s)?\"true\":\"false\", stderr);",x); break;
    case T_FLOAT: emit("{ long double exam_obs_f = (long double)(%s); if (!isfinite(exam_obs_f)) exam_obs_color(1); fprintf(stderr, \"%%.9Lg\", exam_obs_f); exam_obs_reset(); }",x); break;
    case T_DOUBLE: emit("{ long double exam_obs_f = (long double)(%s); if (!isfinite(exam_obs_f)) exam_obs_color(1); fprintf(stderr, \"%%.17Lg\", exam_obs_f); exam_obs_reset(); }",x); break;
    case T_LONGDOUBLE: emit("{ long double exam_obs_f = (long double)(%s); if (!isfinite(exam_obs_f)) exam_obs_color(1); fprintf(stderr, \"%%.21Lg\", exam_obs_f); exam_obs_reset(); }",x); break;
    default: die("unsupported value type");
    }
}
static void prelude(void)
{
    int i;
    fputs("#include <stdio.h>\n#include <stddef.h>\n#include <stdlib.h>\n#include <string.h>\n#include <math.h>\n",out);
    fputs(exam_obs_color_source,out);
    fputs(
        "static inline void exam_obs_escape(unsigned char c, int q) {\n"
        "    if (c == '\\n') fputs(\"\\\\n\", stderr);\n"
        "    else if (c == '\\r') fputs(\"\\\\r\", stderr);\n"
        "    else if (c == '\\t') fputs(\"\\\\t\", stderr);\n"
        "    else if (c == '\\\\' || c == q) { fputc('\\\\', stderr); fputc(c, stderr); }\n"
        "    else if (c < 32 || c == 127) fprintf(stderr, \"\\\\x%02x\", (unsigned)c);\n"
        "    else fputc(c, stderr);\n}\n"
        "static inline void exam_obs_char(unsigned char c, int q) {\n"
        "    fputc(q, stderr); exam_obs_escape(c, q); fputc(q, stderr);\n}\n"
        "static inline void exam_obs_string(const char *s, size_t n, int known) {\n"
        "    size_t i; fputc('\"', stderr);\n"
        "    for (i=0; i<n && s[i]; ++i) exam_obs_escape((unsigned char)s[i], '\"');\n"
        "    fputc('\"', stderr); if (i==n) exam_obs_notice(known?\" [WARN: missing null terminator]\":\" [prefix: observation limit]\",0);\n}\n",out);
    for(i=0;i<nw;++i) if(watches[i].enabled) {
        Watch *w=&watches[i];
        fprintf(out,"#define EXAM_OBS_%d(exam_obs_line, exam_obs_x) do { \\\n",i);
        emit("fprintf(stderr, \"[L%%d] %%s = \", exam_obs_line, \"%s\");",w->decl.name);
        value(w->decl,"exam_obs_x",w->range[0],w->range[1],w->members,0);
        emit("fputc('\\n', stderr);");
        fputs("} while (0)\n",out);
    }
    fputs("#line 1 \"main.c\"\n",out);
}
static int edit_cmp(const void *a,const void *b)
{
    const Edit *x=a,*y=b;
    if(x->pos!=y->pos) return x->pos<y->pos?-1:1;
    return (x->order>y->order)-(x->order<y->order);
}
static void load(void)
{
    FILE *f=fopen("main.c","rb");
    long n; size_t i,j;
    if(!f) die("open main.c in the question folder");
    if(fseek(f,0,SEEK_END) || (n=ftell(f))<0 || (unsigned long)n>MAX_SOURCE ||
       fseek(f,0,SEEK_SET)) die("invalid source size");
    source=malloc((size_t)n+1);
    if(!source) die("out of memory");
    if(fread(source,1,(size_t)n,f)!=(size_t)n || fclose(f)) die("cannot read main.c");
    if(memchr(source,0,(size_t)n)) die("NUL byte in main.c");
    i=n>=3 && (unsigned char)source[0]==239 && (unsigned char)source[1]==187 &&
        (unsigned char)source[2]==191 ? 3:0;
    for(j=0;i<(size_t)n;++i) {
        if(source[i]=='\r' && i+1<(size_t)n && source[i+1]=='\n') continue;
        source[j++]=source[i];
    }
    source[j]=0; length=j;
    if(strstr(source,"\\\n") || strstr(source,"exam_obs_") || strstr(source,"EXAM_OBS_"))
        die("continued lines or reserved observation identifiers");
}
int main(int argc, char **argv)
{
    size_t pos=0;
    int i;
    FILE *old;
    if (!question_folder(argc > 0 ? argv[0] : NULL, __FILE__, "kit/observe.c")) {
        fprintf(stderr, "Cannot find main.c. Keep main.c at the question root and the tools in kit/, then compile and run again.\n");
        return EXIT_FAILURE;
    }
    if (!question_output()) die("cannot create output directory");
    old=fopen("output/debug.c","rb");
    if(old) { fclose(old); if(remove("output/debug.c")) die("cannot remove old debug.c"); }
    load(); lex(); scan();
    for(i=0;i<nm;++i) if(!marks[i].used) warn_at(marks[i].line,"unrecognized @obs placement");
    qsort(edits,(size_t)ne,sizeof edits[0],edit_cmp);
    out=fopen("output/debug.tmp","wb");
    if(!out) die("cannot write debug.tmp");
    if(points) prelude();
    for(i=0;i<ne;++i) {
        if(fwrite(source+pos,1,edits[i].pos-pos,out)!=edits[i].pos-pos) die("write failed");
        fputs(edits[i].text,out); pos=edits[i].pos; free(edits[i].text);
    }
    if(fwrite(source+pos,1,length-pos,out)!=length-pos || ferror(out) || fclose(out))
        die("write failed");
    if(rename("output/debug.tmp","output/debug.c")) die("cannot create debug.c");
    free(source);
    if(!points) { exam_obs_color(0); fputs("[WARN] No observation points generated. Check @obs markers.\n",stderr); exam_obs_reset(); }
    printf("Generated output/debug.c: %d observation points, %d skipped.\n",points,skipped);
    return EXIT_SUCCESS;
}
