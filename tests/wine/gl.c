/* Opens an OpenGL window the way a CAD program does and measures it.
 * Build: x86_64-w64-mingw32-gcc -O2 gl.c -o gl.exe -lopengl32 -lgdi32 -luser32 */
#include <windows.h>
#include <GL/gl.h>
#include <stdio.h>
#include <math.h>

typedef HGLRC (WINAPI *create_t)(HDC, HGLRC, const int *);
typedef BOOL (WINAPI *interval_t)(int);
typedef void (WINAPI *buffers_t)(GLsizei, const GLenum *);

int main(void)
{
    WNDCLASSA wc = { CS_OWNDC, DefWindowProcA, 0, 0, GetModuleHandleA(NULL), NULL, NULL, NULL, NULL, "nxgl" };
    PIXELFORMATDESCRIPTOR pfd = { sizeof(pfd), 1, PFD_DRAW_TO_WINDOW | PFD_SUPPORT_OPENGL | PFD_DOUBLEBUFFER, PFD_TYPE_RGBA, 32 };
    int attribs[] = { 0x2091, 4, 0x2092, 6, 0x9126, 2 /* compatibility, as CAD programs use it */, 0 };
    LARGE_INTEGER f, a, b;
    unsigned char px[4];
    int frames = 0, i, j, draw, read, kept;
    GLuint list;
    create_t create;
    interval_t interval;
    buffers_t buffers;
    GLenum back_left = GL_BACK_LEFT;
    HGLRC ctx;
    HWND w;
    HDC dc;

    RegisterClassA(&wc);
    w = CreateWindowA("nxgl", "nx-linux OpenGL", WS_OVERLAPPEDWINDOW | WS_VISIBLE, 100, 100, 1280, 800, NULL, NULL, NULL, NULL);
    dc = GetDC(w);
    pfd.cDepthBits = 24; pfd.cStencilBits = 8;
    if (!SetPixelFormat(dc, ChoosePixelFormat(dc, &pfd), &pfd)) return puts("FAIL  pixel format"), 1;
    ctx = wglCreateContext(dc);
    wglMakeCurrent(dc, ctx);
    if ((create = (create_t)wglGetProcAddress("wglCreateContextAttribsARB")) && (ctx = create(dc, NULL, attribs))) wglMakeCurrent(dc, ctx);
    if ((interval = (interval_t)wglGetProcAddress("wglSwapIntervalEXT"))) interval(0);
    printf("ok    %s | %s\n", glGetString(GL_RENDERER), glGetString(GL_VERSION));

    /* NX hides the draw buffer inside glPushAttrib/glPopAttrib, asks for it later and sets what it was told */
    glPushAttrib(GL_COLOR_BUFFER_BIT | GL_PIXEL_MODE_BIT);
    glDrawBuffer(GL_NONE); glReadBuffer(GL_FRONT);
    glPopAttrib();
    glGetIntegerv(GL_DRAW_BUFFER, &draw); glGetIntegerv(GL_READ_BUFFER, &read);
    glDrawBuffer(draw); glReadBuffer(read);
    glClearColor(1, 0, 0, 1); glClear(GL_COLOR_BUFFER_BIT); glClearColor(0, 0, 0, 0);
    glReadPixels(5, 5, 1, 1, GL_RGBA, GL_UNSIGNED_BYTE, px);
    kept = draw == GL_BACK && read == GL_BACK && px[0] == 255;
    printf("%s  buffers after glPopAttrib: draw %x, read %x, red %d\n", kept ? "ok  " : "FAIL", draw, read, px[0]);

    /* NX selects the back buffer with glDrawBuffers once and expects it to stay after SwapBuffers */
    if ((buffers = (buffers_t)wglGetProcAddress("glDrawBuffers"))) buffers(1, &back_left);
    SwapBuffers(dc);
    glGetIntegerv(GL_DRAW_BUFFER, &draw);
    glClearColor(0, 1, 0, 1); glClear(GL_COLOR_BUFFER_BIT); glClearColor(0, 0, 0, 0);
    glReadPixels(5, 5, 1, 1, GL_RGBA, GL_UNSIGNED_BYTE, px);
    printf("%s  buffer after SwapBuffers: draw %x, green %d\n", draw == GL_BACK_LEFT && px[1] == 255 ? "ok  " : "FAIL", draw, px[1]);
    kept &= draw == GL_BACK_LEFT && px[1] == 255;
    glDrawBuffer(GL_BACK);

    glEnable(GL_DEPTH_TEST); glEnable(GL_LIGHTING); glEnable(GL_LIGHT0);
    list = glGenLists(1);
    glNewList(list, GL_COMPILE);
    for (i = 0; i < 1000; i++) /* one million triangles */
    {
        glBegin(GL_TRIANGLE_STRIP);
        for (j = 0; j <= 500; j++)
        {
            float u = i * 0.00628318f, v = j * 0.00628318f, du = u + 0.00628318f;
            glNormal3f(cosf(u) * sinf(v), sinf(u) * sinf(v), cosf(v)); glVertex3f(.8f * cosf(u) * sinf(v), .8f * sinf(u) * sinf(v), .8f * cosf(v));
            glNormal3f(cosf(du) * sinf(v), sinf(du) * sinf(v), cosf(v)); glVertex3f(.8f * cosf(du) * sinf(v), .8f * sinf(du) * sinf(v), .8f * cosf(v));
        }
        glEnd();
    }
    glEndList();
    QueryPerformanceFrequency(&f); QueryPerformanceCounter(&a);
    do
    {
        MSG m;
        while (PeekMessageA(&m, NULL, 0, 0, PM_REMOVE)) DispatchMessageA(&m);
        glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT);
        glLoadIdentity(); glRotatef(frames * .5f, 1, 1, 0);
        glCallList(list);
        if (!frames) { glReadPixels(640, 380, 1, 1, GL_RGBA, GL_UNSIGNED_BYTE, px); printf("%s  the shape is visible: %d %d %d\n", px[0] ? "ok  " : "FAIL", px[0], px[1], px[2]); }
        SwapBuffers(dc);
        frames++;
        QueryPerformanceCounter(&b);
    } while (b.QuadPart - a.QuadPart < 4 * f.QuadPart);
    printf("ok    %.0f frames per second, 1 million triangles, GL error %x\n", frames * (double)f.QuadPart / (b.QuadPart - a.QuadPart), glGetError());
    return px[0] && kept ? 0 : 1;
}
