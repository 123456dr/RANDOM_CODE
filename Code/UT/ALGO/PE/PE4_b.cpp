// 費氏數列
#include<bits/stdc++.h>
using namespace std;
#define int long long

vector<int>val(91, 0);
void solve(){
    int n;
    while(cin>>n && n){
        cout<<val[n]<<endl;
    }
}

signed main(){
    ios::sync_with_stdio(0);
    cin.tie(0);int t = 1;
    val[0] = 1;
    val[1] = 1;
    auto f = [&]() -> void{
        for(int i=2;i<=90;i++){
            val[i] = val[i-1]+val[i-2];
        }
    };
    //cin>>t;
    f();
    while(t--)solve();
    return 0;
}